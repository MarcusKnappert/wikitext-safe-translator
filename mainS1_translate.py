"""
mainS1.py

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

    
Structure: (templates not in subfolder yet)
    
wikipedia_translator/
├── mainS1_translate.py          # Renamed slightly for clarity
├── mainS2_finalize.py
├── mainS3_publish.py
├── config.py                    # Single source of truth for GERMAN_ARTICLE, etc.
├── templates/
│   └── chembox_template.txt     # Extracted from b_placeholders_4
├── core/                        # Grouping the logic modules together
│   ├── placeholders.py          # Formerly b_placeholders_4.py
│   ├── rule_modifications.py    # Merged with c_replacements.py
│   └── wiki_api_handler.py      
├── temp_data/                   # Your existing temporary I/O folder
└── requirements.txt

"""

import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Iterable, Tuple, Dict, Any, Callable, Optional

from dotenv import load_dotenv
import deepl

# --- NEW IMPORTS ---
from config import * 
from core.placeholders import process_text_with_placeholders  # Assuming b_placeholders_4.py is renamed
from core.rule_based_modifications import rule_based_modifications, DEFAULT_REPLACEMENTS
from core.wiki_api_handler import get_wiki_data, fetch_mapped_categories

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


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
There are currently two types of transformation function:
- use the wmparserfromhell to modify / extract Wikipedia templates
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
    processor: Callable[[str], Tuple[str, dict]] = process_text_with_placeholders,
    **kwargs
) -> Tuple[str, dict]:
    return processor(text, **kwargs)


# -------------------------
# DeepL API helpers
# -------------------------
def translate_text_via_API() -> deepl.Translator:
    """
    Creates and returns a DeepL Translator instance using the DEEPL_AUTH_KEY
    from environment variables or a .env file.
    """

    load_dotenv()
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

    result = translator.translate_text(text, source_lang="DE", target_lang=target_lang)
    return getattr(result, "text", str(result))


# -------------------------
# Postprocessing
# -------------------------
def insert_prompt(text: str, prompt_path: str) -> str:
    """
    Reads the full content from `prompt_path` and inserts it at the very beginning
    of the given text. Returns the combined string.
    """
    prompt_text = read_file(prompt_path)
    return prompt_text + "\n" + text


def parse_article_titles(configured_titles: str) -> list[str]:
    """Split a newline-separated article setting into non-empty titles."""
    titles = [title.strip() for title in configured_titles.splitlines() if title.strip()]
    if not titles:
        raise ValueError("At least one article title must be configured in GERMAN_ARTICLE.")
    return titles


# -------------------------
# Orchestration / pipeline
# -------------------------
def run_pipeline(
    german_article_title: str,
    target_lang: str,
    prompt_path: str,
    *,
input_mode: str = INPUT_MODE,
    input_file_path: str | Path = INPUT_FILE_PATH,
    enable_translation: bool = ENABLE_TRANSLATION,
    translator: Optional[Any] = None,
    replacements: Optional[Iterable[Tuple[str, str]]] = None,
    placeholder_processor: Callable = wrap_process_placeholders,
) -> None:

    # Set up temp_data folder
    script_dir = Path(__file__).parent.absolute()
    temp_dir = script_dir / "temp_data"
    temp_dir.mkdir(exist_ok=True)
    
    # Define intermediate paths inside temp_data
    placeholders_path = temp_dir / f"{german_article_title}.json"
    llm_output_path = temp_dir / f"output 1 translation with placeholders_{german_article_title}_LLM.txt"
    plain_output_path = temp_dir / f"output 1 translation with placeholders_{german_article_title}_plain.txt"

    # Step 1: Obtain source text (API vs FILE)
    if input_mode.upper() == "FILE":
        logger.info(f"Loading input text from file: {input_file_path}")
        input_text = read_file(input_file_path)
        en_title = None
        de_categories = []
    else:
        logger.info(f"Fetching content via API for: {german_article_title}")
        input_text, en_title, de_categories = get_wiki_data(german_article_title)
        if not input_text:
            logger.error("Article not found.")
            return

    # Step 2: Apply replacements
    active_replacements = replacements if replacements is not None else DEFAULT_REPLACEMENTS
    preprocessed_text, extracted_data = rule_based_modifications(input_text, active_replacements)

    # Step 3: Process placeholders
    processed_text, placeholders_dict = placeholder_processor(
        preprocessed_text,
        extracted_data=extracted_data 
    )

    # Step 4: Translate (or skip if disabled)
    if enable_translation:
        logger.info("Translating text via DeepL API...")
        if translator is None:
            translator = translate_text_via_API()
        translated_text = translate_text(processed_text, translator, target_lang=target_lang)
    else:
        logger.info("Translation toggled OFF in config. Skipping translation.")
        translated_text = processed_text

    # Step 5: Fetch and Append English Categories
    if de_categories:
        logger.info("Mapping categories to English equivalents...")
        en_categories = fetch_mapped_categories(de_categories)
        if en_categories:
            cat_string = "\n" + "\n".join([f"[[Category:{c.replace('Category:', '')}]]" for c in en_categories])
            translated_text += cat_string

    # Step 6: Regex cleanup for excess line breaks
    logger.info("Cleaning up whitespace...")
    translated_text = re.sub(r'\n{4,}', '\n\n\n', translated_text)

    # Step 7: Add the prompt only to the LLM copy.
    llm_text = insert_prompt(translated_text, prompt_path)
    llm_text = re.sub(r'\n{4,}', '\n\n\n', llm_text)

    # Step 8: Save temporary outputs + Metadata into temp_data
    placeholders_dict["_metadata"] = {
        "german_title": german_article_title,
        "existing_en_title": en_title,
        "input_mode": input_mode,
        "translation_enabled": enable_translation,
        "created_at": datetime.now().isoformat()
    }
    
    save_json(placeholders_dict, placeholders_path)
    save_text(llm_text, llm_output_path)
    save_text(translated_text, plain_output_path)
    logger.info(f"Pipeline completed. Intermediate files saved in 'temp_data/'.")

if __name__ == "__main__":
    for german_article_title in parse_article_titles(GERMAN_ARTICLE):
        run_pipeline(
            german_article_title=german_article_title,
            target_lang=TARGET_LANG,
            prompt_path=PROMPT_PATH
        )