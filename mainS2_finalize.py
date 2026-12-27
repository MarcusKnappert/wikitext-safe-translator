# mainS2.py

import json
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path

import requests

# Import from config
from config import GERMAN_ARTICLE, CLEANUP_DAYS
from core.wiki_api_handler import render_wikitext

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

def cleanup_old_temp_files(temp_dir: Path):
    """Delete generated files older than CLEANUP_DAYS based on JSON metadata."""
    if not temp_dir.exists():
        return
        
    cutoff_date = datetime.now() - timedelta(days=CLEANUP_DAYS)
    
    for file_path in temp_dir.glob("*.json"):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                
            created_at_str = data.get("_metadata", {}).get("created_at")
            if created_at_str:
                created_at = datetime.fromisoformat(created_at_str)
                if created_at < cutoff_date:
                    article_title = data.get("_metadata", {}).get("german_title", file_path.stem)
                    file_path.unlink(missing_ok=True)
                    related_paths = (
                        temp_dir / f"output 1 translation with placeholders_{article_title}.txt",
                        temp_dir / f"output 1 translation with placeholders_{article_title}_LLM.txt",
                        temp_dir / f"output 1 translation with placeholders_{article_title}_plain.txt",
                        temp_dir / f"Artikel {article_title}.txt",
                        temp_dir / f"Artikel {article_title}.html",
                    )
                    for related_path in related_paths:
                        related_path.unlink(missing_ok=True)
                        
                    logging.info(f"Cleaned up old temporary files for: {article_title}")
        except Exception as e:
            logging.error(f"Failed to process {file_path.name} during cleanup: {e}")


def parse_article_titles(configured_titles: str) -> list[str]:
    """Split a newline-separated article setting into non-empty titles."""
    titles = [title.strip() for title in configured_titles.splitlines() if title.strip()]
    if not titles:
        raise ValueError("At least one article title must be configured in GERMAN_ARTICLE.")
    return titles


def finalize_article(german_article_title: str, temp_dir: Path):
    placeholders_file_path = temp_dir / f"{german_article_title}.json"
    translated_input_path = temp_dir / f"output 1 translation with placeholders_{german_article_title}_LLM.txt"

    # Load placeholders and metadata
    if not placeholders_file_path.exists():
        logging.error(f"Placeholders file not found at: {placeholders_file_path}")
        return

    try:
        with open(placeholders_file_path, "r", encoding="utf-8") as f:
            placeholders_dict = json.load(f)
    except Exception as e:
        logging.error(f"Failed to load JSON: {e}")
        return

    # Extract metadata object
    metadata = placeholders_dict.pop("_metadata", {})
    german_title = metadata.get("german_title", german_article_title)
    logging.info(f"Processing final output for article: {german_title}")

    # Read the translated text
    if not translated_input_path.exists():
        logging.error(f"Translated file not found at: {translated_input_path}")
        return

    try:
        with open(translated_input_path, "r", encoding="utf-8") as f:
            final_text = f.read()
    except Exception as e:
        logging.error(f"Failed to read translated text: {e}")
        return

    # Restore original content by replacing placeholders
    for placeholder, original_content in placeholders_dict.items():
        if placeholder in final_text:
            final_text = final_text.replace(placeholder, original_content)
        else:
            logging.warning(f"Placeholder {placeholder} not found in the translated text.")

    # Extract English title
    match = re.search(r"'''(.*?)'''", final_text)
    if match:
        raw_title = match.group(1).strip()
        target_en_title = re.sub(r'\[\[(?:[^|\]]*\|)?([^\]]+)\]\]', r'\1', raw_title)
        logging.info(f"Extracted target English title: {target_en_title}")
    else:
        target_en_title = german_title
        logging.warning(f"No bold title found. Fallback to German title: {german_title}")

    metadata["target_en_title"] = target_en_title

    # Save final article text file in temp_data
    output_filename = f"Artikel {german_title}.txt"
    final_output_path = temp_dir / output_filename

    try:
        with open(final_output_path, "w", encoding="utf-8") as f:
            f.write(final_text)
        logging.info(f"Successfully saved final article to: {output_filename}")
    except Exception as e:
        logging.error(f"Failed to save final file: {e}")
        return

    # Render finalized wikitext locally; this does not publish an article.
    html_output_path = temp_dir / f"Artikel {german_title}.html"
    try:
        rendered_html = render_wikitext(target_en_title, final_text)
        html_output_path.write_text(rendered_html, encoding="utf-8")
        logging.info(f"Successfully saved rendered HTML to: {html_output_path.name}")
    except (requests.RequestException, ValueError, RuntimeError, OSError) as e:
        logging.error(f"Failed to render or save HTML for '{german_title}': {e}")

    # Save full dictionary back to JSON (preserving placeholders + updated metadata)
    placeholders_dict["_metadata"] = metadata
    try:
        with open(placeholders_file_path, "w", encoding="utf-8") as f:
            json.dump(placeholders_dict, f, ensure_ascii=False, indent=4)
        logging.info("Updated metadata saved successfully in temp_data.")
    except Exception as e:
        logging.error(f"Failed to save updated metadata: {e}")

def finalize_translation():
    script_dir = Path(__file__).parent.absolute()
    temp_dir = script_dir / "temp_data"

    # Run routine folder cleanup for files older than CLEANUP_DAYS
    cleanup_old_temp_files(temp_dir)

    for german_article_title in parse_article_titles(GERMAN_ARTICLE):
        finalize_article(german_article_title, temp_dir)

if __name__ == "__main__":
    finalize_translation()