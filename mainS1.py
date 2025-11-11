"""
translate_with_placeholders.py

Short description:
Applies an AI-based translation (via API) to a text file while preserving non-translatable elements (e.g., Wikimedia markup or templates) by applying placeholder protection. Further, some elements of the Wikimedia markup are translated via static regex.

This script performs three main transformation steps:

1. Apply static mwparserfromhell / regex-based preprocessing
   (via `apply_replacements`).
2. Apply placeholder processing to protect segments that must not be translated
   (via `wrap_process_placeholders`).
3. Translate the remaining text via API
   (via `translate_text`).


Architectural decision: processing order
----------------------------------------
Placeholders are required to protect fragments that must not be translated
(e.g., Wikipedia templates, markup, or code). Therefore, they must be introduced
*before* the translation step — otherwise the translator could alter or remove
those fragments, defeating the purpose of placeholder protection.

The key design choice is whether to perform the static, regex-based preprocessing
before or after placeholder processing / translation.

Wikimedia/Wikipedia markup is deterministic and follows a well-defined syntax.
This allows predictable, rule-based preprocessing. By applying regex replacements
*first*, we normalize and simplify the markup in a controlled and reproducible way.

Only afterwards we insert placeholders and pass the text to the AI-based translation, which is inherently non-deterministic. This sequence ensures a predictable and controllable outcome.

Preferred sequence is thus:
    (a) Regex-based preprocessing
    (b) Placeholder insertion
    (c) AI-based translation

"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Iterable, Tuple, Dict, Any, Callable, Optional

from dotenv import load_dotenv
from b_placeholders_4 import process_text_with_placeholders
from rule_based_modifications import rule_based_modifications
from c_replacements import replacements as default_replacements  # keep until renamed to rule_based_replacements.py
import deepl

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# -------------------------
# I/O (input / output) helpers 
# -------------------------
def read_file(path: str | Path, encoding: str = "utf-8") -> str:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Input file not found: {p}")
    return p.read_text(encoding=encoding)


def save_text(text: str, path: str | Path, encoding: str = "utf-8") -> None:
    Path(path).write_text(text, encoding=encoding)


def save_json(
    obj: Any,
    path: str | Path,
    encoding: str = "utf-8",
    ensure_ascii: bool = False,
    indent: int = 4,
) -> None:
    with open(path, "w", encoding=encoding) as fh:
        json.dump(obj, fh, ensure_ascii=ensure_ascii, indent=indent)


# -------------------------
# Pure / transformation functions
# -------------------------
'''
There are currently two types of transformation function, one missing:
- [missing:] use the wmparserfromhell to modify / extract Wikipedia templates
- regex replacements (def apply replacements)
- introduction of placeholders (def wrap_process_placeholders)
'''

def apply_replacements(text: str, replacements: Iterable[Tuple[str, str]]) -> str:
    """
    Applies a list/iterable of (pattern, replacement) tuples using re.sub.
    Returns the transformed text.
    """
    for pattern, replacement in replacements:
        text = re.sub(pattern, replacement, text)
    return text


# Thin wrapper for def process_text_with_placeholders() so tests can override this easily if needed.
def wrap_process_placeholders(
    text: str,
    processor: Callable[[str], Tuple[str, Dict[str, str]]] = process_text_with_placeholders,
) -> Tuple[str, Dict[str, str]]:
    """
    Calls the placeholder processor and returns (processed_text, placeholders_dict).
    Default uses your b_placeholders_4.process_text_with_placeholders.
    """
    return processor(text)


# -------------------------
# DeepL API helpers
# -------------------------
def translate_text_via_API() -> deepl.Translator:
    """
    Creates and returns a DeepL Translator instance using the DEEPL_AUTH_KEY
    from environment variables or a .env file.
    """
    load_dotenv()  # load .env if present
    auth_key = os.getenv("DEEPL_AUTH_KEY")
    if not auth_key:
        raise ValueError("DeepL API authentication key not found in environment.")
    logger.info("DeepL translator created successfully from environment variable.")
    return deepl.Translator(auth_key)


def translate_text(text: str, translator: Any, target_lang: str = "EN-US") -> str:
    """
    Thin wrapper around translator.translate_text for easier testing.
    Keeps all DeepL communication in one place.
    """
    result = translator.translate_text(text, target_lang=target_lang)
    return getattr(result, "text", str(result))


# -------------------------
# Postprocessing
# -------------------------
def insert_prompt(text: str, prompt_path: str = "manuell prompt 2 aktuell.txt") -> str:
    """
    Reads the full content from `prompt_path` and inserts it at the very beginning
    of the given text. Returns the combined string.
    """
    prompt_text = read_file(prompt_path)
    return prompt_text + "\n" + text


# -------------------------
# Orchestration / pipeline
# -------------------------
def run_pipeline(
    input_path: str | Path,
    placeholders_path: str | Path,
    output_path: str | Path,
    *,
    translator: Optional[Any] = None,
    target_lang: str = "EN-US",
    replacements: Optional[Iterable[Tuple[str, str]]] = None,
    placeholder_processor: Callable[[str], Tuple[str, Dict[str, str]]] = wrap_process_placeholders,
) -> None:


    # Step 1: Read input
    logger.info("Reading input file: %s", input_path)
    input_text = read_file(input_path)

    # Step 2: Apply replacements
    active_replacements = replacements if replacements is not None else default_replacements
    logger.info("Applying rule-based modifications (mwparser + regex)")
    preprocessed_text = rule_based_modifications(input_text, active_replacements)

    # Step 3: Process placeholders
    logger.info("Processing placeholders")
    processed_text, placeholders_dict = placeholder_processor(preprocessed_text)

    # Step 4: Get or build translator
    if translator is None:
        logger.info("Constructing from DEEPL_AUTH_KEY environment variable; as no alternative translator injected")
        translator = translate_text_via_API()

    # Step 5: Translate via thin wrapper
    logger.info("Translating processed text")
    translated_text = translate_text(processed_text, translator, target_lang=target_lang)

    # Step 6: Insert manual prompt at the beginning
    logger.info("Inserting manual prompt from 'manuell prompt 2 aktuell.txt'")
    translated_text = insert_prompt(translated_text)

    # Step 7: Save outputs
    logger.info("Saving placeholders to: %s", placeholders_path)
    save_json(placeholders_dict, placeholders_path)

    logger.info("Saving translated text to: %s", output_path)
    save_text(translated_text, output_path)

    logger.info("Pipeline finished successfully")


# -------------------------
# CLI entrypoint (keeps module import safe)
# -------------------------
def _cli_defaults():
    return {
        "input_file_name": "input.txt",
        "placeholders_file_name": "placeholders.json",
        "output_file_name": "output 1 translation with placeholders.txt",
    }


if __name__ == "__main__":
    defaults = _cli_defaults()
    run_pipeline(
        defaults["input_file_name"],
        defaults["placeholders_file_name"],
        defaults["output_file_name"],
    )
