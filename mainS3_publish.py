# mainS3.py

import json
import logging
from datetime import date
from pathlib import Path
import pywikibot

# Import from config
from config import GERMAN_ARTICLE

IGNORE_LIST_FILE = Path(__file__).parent / "article_search" / "ignore_list.txt"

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


def append_ignore_list_entry(
    german_title: str,
    ignore_list_path: Path | None = None,
    today: date | None = None,
) -> bool:
    """Append a published German title unless the ignore list already has it."""
    if not german_title.strip():
        raise ValueError("The German article title must not be empty.")

    path = ignore_list_path or IGNORE_LIST_FILE
    entry_date = (today or date.today()).isoformat()
    with path.open("a+", encoding="utf-8") as ignore_list:
        ignore_list.seek(0)
        lines = ignore_list.readlines()
        if any(line.partition("|")[0].strip() == german_title for line in lines):
            logging.info("Ignore-list entry already exists for '%s'.", german_title)
            return False

        if lines and not lines[-1].endswith(("\n", "\r")):
            ignore_list.write("\n")
        ignore_list.write(f"{german_title} | {entry_date} | Translated already.\n")

    logging.info("Added '%s' to the ignore list.", german_title)
    return True


def configure_wikidata_username() -> None:
    """Reuse the configured English Wikipedia account for Wikidata login."""
    wikipedia_usernames = pywikibot.config.usernames.get("wikipedia", {})
    username = wikipedia_usernames.get("en") or wikipedia_usernames.get("*")
    if not username:
        return

    wikidata_usernames = pywikibot.config.usernames.setdefault("wikidata", {})
    wikidata_usernames.setdefault("wikidata", username)


def add_wikidata_sitelink(german_title: str, english_title: str) -> bool:
    """Add the English Wikipedia page to the existing German article's item."""
    configure_wikidata_username()
    german_site = pywikibot.Site("de", "wikipedia")
    german_page = pywikibot.Page(german_site, german_title)
    item = pywikibot.ItemPage.fromPage(german_page)
    english_site = pywikibot.Site("en", "wikipedia")

    try:
        existing_title = item.getSitelink(english_site)
    except pywikibot.exceptions.NoSiteLinkError:
        pass
    else:
        if existing_title == english_title:
            logging.info(
                "English sitelink '%s' already exists for '%s'.",
                english_title,
                german_title,
            )
            return True
        logging.warning(
            "Wikidata item for '%s' already has a different English sitelink "
            "('%s'); leaving it unchanged.",
            german_title,
            existing_title,
        )
        return False

    item.site.login()
    item.setSitelink(
        pywikibot.Page(english_site, english_title),
        summary=f"Adding English Wikipedia sitelink for {german_title}",
    )
    logging.info(
        "Added English Wikipedia sitelink '%s' to the Wikidata item for '%s'.",
        english_title,
        german_title,
    )
    return True


def log_wikidata_maxlag_failure(english_title: str, was_published: bool) -> None:
    article_status = (
        "The English article remains published."
        if was_published
        else "The existing English article was not changed."
    )
    logging.error(
        "Wikidata did not complete the sitelink operation for '%s': Wikimedia's "
        "maxlag safeguard kept rejecting API requests until Pywikibot exhausted "
        "its retries. This indicates temporary server/replica lag, not an "
        "account-permission error. %s No sitelink change was confirmed; retry "
        "later. The maxlag safeguard was not bypassed.",
        english_title,
        article_status,
    )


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
            f"Die Seite '{target_en_title}' existiert bereits auf der englischen Wikipedia; "
            "sie wird nicht überschrieben."
        )
        try:
            linked = add_wikidata_sitelink(german_title, target_en_title)
        except pywikibot.exceptions.MaxlagTimeoutError:
            log_wikidata_maxlag_failure(target_en_title, was_published=False)
        except (pywikibot.exceptions.Error, OSError):
            logging.exception(
                "Existing English article '%s' could not be linked on Wikidata.",
                target_en_title,
            )
        else:
            if linked:
                try:
                    append_ignore_list_entry(german_title)
                except OSError:
                    logging.exception(
                        "Could not record linked article '%s' in the ignore list.",
                        german_title,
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

    try:
        append_ignore_list_entry(german_title)
    except OSError:
        logging.exception(
            "Could not record published article '%s' in the ignore list.",
            german_title,
        )

    try:
        add_wikidata_sitelink(german_title, target_en_title)
    except pywikibot.exceptions.MaxlagTimeoutError:
        log_wikidata_maxlag_failure(target_en_title, was_published=True)
    except (pywikibot.exceptions.Error, OSError):
        logging.exception(
            "English article '%s' was published, but its Wikidata sitelink "
            "could not be added.",
            target_en_title,
        )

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