# mainS3.py

import json
import logging
from pathlib import Path
import pywikibot

# Import from config
from config import GERMAN_ARTICLE

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)


def parse_article_titles(configured_titles: str) -> list[str]:
    """Split a newline-separated article setting into non-empty titles."""
    titles = [title.strip() for title in configured_titles.splitlines() if title.strip()]
    if not titles:
        raise ValueError("At least one article title must be configured in GERMAN_ARTICLE.")
    return titles


def publish_article(german_article_title: str):
    script_dir = Path(__file__).parent.absolute()
    temp_dir = script_dir / "temp_data"
    placeholders_file_path = temp_dir / f"{german_article_title}.json"

    # 1. Load metadata
    if not placeholders_file_path.exists():
        logging.error(f"Placeholders file not found at: {placeholders_file_path}")
        return

    try:
        with open(placeholders_file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        logging.error(f"Failed to load JSON: {e}")
        return

    metadata = data.get("_metadata", {})
    german_title = metadata.get("german_title")
    existing_en_title = metadata.get("existing_en_title")
    target_en_title = metadata.get("target_en_title")

    # 2. Safety Check 1: Did an interwiki link already exist?
    if existing_en_title:
        logging.warning(
            f"ABBRUCH: Für '{german_title}' existiert bereits ein englischer Artikel "
            f"laut Wikidata/Interwiki-Link ('{existing_en_title}')."
        )
        return

    if not target_en_title:
        logging.error("ABBRUCH: Keines der Ziel-Lemmata ('target_en_title') konnte gefunden werden.")
        return

    # 3. Read final article text file from the main directory
    article_file_path = temp_dir / f"Artikel {german_title}.txt"
    if not article_file_path.exists():
        logging.error(f"ABBRUCH: Artikeldatei '{article_file_path.name}' nicht gefunden.")
        return

    try:
        with open(article_file_path, "r", encoding="utf-8") as f:
            article_text = f.read()
    except Exception as e:
        logging.error(f"Fehler beim Lesen der Artikeldatei: {e}")
        return

    # 4. Connect to English Wikipedia
    site = pywikibot.Site("en", "wikipedia")
    site.login()

    page = pywikibot.Page(site, target_en_title)

    # 5. Safety Check 2: Does target title already exist on EN Wikipedia?
    if page.exists():
        logging.warning(
            f"ABBRUCH: Die Seite '{target_en_title}' existiert bereits auf der englischen Wikipedia."
        )
        return

    # 6. Publish Article
    logging.info(f"Erstelle Artikel '{target_en_title}' im Hauptnamensraum...")
    page.text = article_text
    page.save(
        summary=f"Creating translated article from German Wikipedia ({german_title})",
        createonly=True
    )
    logging.info(f"Artikel '{target_en_title}' erfolgreich erstellt.")

    # 7. Create talk page
    talk_page = page.toggleTalkPage()
    if not talk_page.exists():
        talk_page.text = f"{{{{translated|de|{german_title}}}}}"
        talk_page.save(
            summary="Adding translation template",
            createonly=True
        )
        logging.info(f"Diskussionsseite 'Talk:{target_en_title}' erfolgreich angelegt.")
    else:
        logging.warning(f"Diskussionsseite 'Talk:{target_en_title}' existiert bereits.")

if __name__ == "__main__":
    for german_article_title in parse_article_titles(GERMAN_ARTICLE):
        publish_article(german_article_title)