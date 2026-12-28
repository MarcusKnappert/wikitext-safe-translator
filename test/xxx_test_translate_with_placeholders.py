"""

Run with: 

(.venv) sandra@penguin:~/Linux_file_test/skript_wikipedia_uebersetzung$ python -m pytest -v

So run it in the virtual environment and in the right folder.

pytest test suite for translate_with_placeholders.py
Covers:
 - apply_replacements pure function
 - translate_text with a fake translator object
 - run_pipeline end-to-end with temporary files (all external deps mocked)
"""

import json
from types import SimpleNamespace

import pytest
from pathlib import Path

import mainS1 as module


# -------------------------
# Tests for pure functions
# -------------------------
def test_apply_replacements_basic():
    text = "Hello 123, foo!"
    replacements = [(r"\d+", "NUM"), (r"foo", "bar")]
    out = module.apply_replacements(text, replacements)
    assert out == "Hello NUM, bar!"


# -------------------------
# translate_text with a fake translator
# -------------------------
class FakeResult:
    def __init__(self, text):
        self.text = text


class FakeTranslator:
    def __init__(self, prefix="(translated) "):
        self.prefix = prefix
        self.calls = []

    def translate_text(self, text, target_lang="EN-US"):
        self.calls.append((text, target_lang))
        return FakeResult(self.prefix + text)


def test_translate_text_with_fake_translator():
    fake = FakeTranslator(prefix="X-")
    res = module.translate_text("abc", fake, target_lang="DE")
    assert res == "X-abc"
    assert fake.calls == [("abc", "DE")]


# -------------------------
# End-to-end pipeline test (files + mocking)
# -------------------------
def test_run_pipeline_with_temp_files_and_mocks(tmp_path, monkeypatch):
    # Prepare input file
    input_path = tmp_path / "input.txt"
    input_text = "This is number 100 and PLACEHOLDER"
    input_path.write_text(input_text, encoding="utf-8")

    # Prepare expected replacements (override defaults)
    replacements = [(r"\d+", "###NUM###")]

    # Mock placeholder processor to replace "PLACEHOLDER" with a token and return mapping
    def fake_processor(text):
        processed = text.replace("PLACEHOLDER", "<PH_1>")
        placeholders = {"<PH_1>": "PLACEHOLDER"}
        return processed, placeholders

    # Fake translator that uppercases and adds a marker
    class TranslatorMock:
        def translate_text(self, text, target_lang="EN-US"):
            # Emulate object with .text property
            return SimpleNamespace(text=f"[{target_lang}] {text.upper()}")

    translator = TranslatorMock()

    placeholders_path = tmp_path / "placeholders.json"
    output_path = tmp_path / "output.txt"

    # Run pipeline with injected components
    module.run_pipeline(
        input_path,
        placeholders_path,
        output_path,
        translator=translator,
        target_lang="EN-US",
        replacements=replacements,
        placeholder_processor=fake_processor,
    )

    # Validate placeholders file content
    ph = json.loads(placeholders_path.read_text(encoding="utf-8"))
    assert ph == {"<PH_1>": "PLACEHOLDER"}

    # Validate translated output exists and contains expected transformed/translated text
    out_text = output_path.read_text(encoding="utf-8")
    # After replacing digits -> ###NUM### and placeholder -> <PH_1>, then translation uppercases
    assert "[EN-US]" in out_text
    assert "###NUM###" in out_text
    assert "<PH_1>" in out_text


# -------------------------
# Error cases
# -------------------------
def test_read_file_missing_raises():
    with pytest.raises(FileNotFoundError):
        module.read_file("this_file_does_not_exist_hopefully.txt")
