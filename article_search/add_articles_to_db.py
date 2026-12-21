"""Save German Wikipedia category articles and their English counterparts to SQLite.

Stores full wikitext, when each text was last retrieved, and the pageview totals
for the last 30 complete UTC days. Credentials come from Pywikibot's user-config.py.
"""

from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path
import sqlite3

# Keep private Pywikibot configuration outside article_search and out of source control.
REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("PYWIKIBOT_DIR", str(REPOSITORY_ROOT))

import pywikibot


# Settings
CATEGORY_TITLE = "Pharmazeutischer Hilfsstoff"
CATEGORY_DEPTH: int = 2  # 0: category only; 1+: include that many subcategory levels
PAGEVIEWS_DAYS = 30
DATABASE_FILE = Path(__file__).resolve().parent / "wikipedia_articles.db"

# Reuse the English username configured in user-config.py for both wikis.
USERNAMES = pywikibot.config.usernames.setdefault("wikipedia", {})
USERNAME = USERNAMES.get("en") or USERNAMES.get("*")
if not USERNAME:
    raise RuntimeError(
        "No English Wikipedia username found in user-config.py. "
        "Configure usernames['wikipedia']['en'] first."
    )
USERNAMES.setdefault("de", USERNAME)
pywikibot.config.user_agent_description = (
    "Wikipedia category research script "
    f"(https://en.wikipedia.org/wiki/User:{USERNAME.replace(' ', '_')})"
)
# Pywikibot waits at least this long between API requests to each wiki.
pywikibot.config.minthrottle = max(pywikibot.config.minthrottle, 0.5)

COLUMNS = (
    "german_title", "category_title", "german_url", "german_text",
    "german_text_saved_at", "english_title", "english_url", "english_text",
    "english_text_saved_at", "german_pageviews_30d",
    "german_pageviews_unavailable_days", "german_pageviews_start_date",
    "german_pageviews_end_date", "german_pageviews_updated_at",
    "english_pageviews_30d", "english_pageviews_unavailable_days",
    "english_pageviews_start_date", "english_pageviews_end_date",
    "english_pageviews_updated_at", "first_seen_at", "last_checked_at",
    "last_error",
)

ENGLISH_FIELDS = COLUMNS[5:9] + COLUMNS[14:19]


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def login(site: pywikibot.site.APISite) -> None:
    try:
        site.login()
        user = site.user()
    except Exception as exc:
        raise RuntimeError(
            f"Could not log in to {site}. Check user-config.py and password_file."
        ) from exc
    if user is None:
        raise RuntimeError(f"Pywikibot did not confirm a logged-in user on {site}.")
    print(f"Logged in to {site}: {user}")


def initialise_database(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS articles (
            german_title TEXT PRIMARY KEY,
            category_title TEXT NOT NULL,
            german_url TEXT,
            german_text TEXT,
            german_text_saved_at TEXT,
            english_title TEXT,
            english_url TEXT,
            english_text TEXT,
            english_text_saved_at TEXT,
            german_pageviews_30d INTEGER,
            german_pageviews_unavailable_days INTEGER,
            german_pageviews_start_date TEXT,
            german_pageviews_end_date TEXT,
            german_pageviews_updated_at TEXT,
            english_pageviews_30d INTEGER,
            english_pageviews_unavailable_days INTEGER,
            english_pageviews_start_date TEXT,
            english_pageviews_end_date TEXT,
            english_pageviews_updated_at TEXT,
            first_seen_at TEXT NOT NULL,
            last_checked_at TEXT NOT NULL,
            last_error TEXT
        )
    """)
    db.commit()


def load_record(db: sqlite3.Connection, page: pywikibot.Page) -> dict:
    title = page.title()
    row = db.execute(
        "SELECT * FROM articles WHERE german_title = ?", (title,)
    ).fetchone()
    if row:
        record = dict(row)
    else:
        stamp = now_utc()
        record = {column: None for column in COLUMNS}
        record.update(german_title=title, first_seen_at=stamp)
    record.update(
        german_title=title,
        category_title=CATEGORY_TITLE,
        german_url=page.full_url(),
        last_checked_at=now_utc(),
    )
    return record


def save_record(db: sqlite3.Connection, record: dict) -> None:
    names = ", ".join(COLUMNS)
    values = ", ".join("?" for _ in COLUMNS)
    updates = ", ".join(
        f"{name}=excluded.{name}"
        for name in COLUMNS
        if name not in ("german_title", "first_seen_at")
    )
    db.execute(
        f"INSERT INTO articles ({names}) VALUES ({values}) "
        f"ON CONFLICT(german_title) DO UPDATE SET {updates}",
        [record.get(name) for name in COLUMNS],
    )
    db.commit()  # Commit each article so completed work survives interruption.


def find_english_page(
    german_site: pywikibot.site.APISite,
    german_page: pywikibot.Page,
    english_site: pywikibot.site.APISite,
) -> pywikibot.Page | None:
    data = german_site.simple_request(
        action="query", prop="langlinks", titles=german_page.title(),
        lllang="en", lllimit=1, redirects=1, formatversion=2,
    ).submit()
    pages = data.get("query", {}).get("pages", [])
    if not pages or "missing" in pages[0]:
        return None
    links = pages[0].get("langlinks", [])
    title = links[0].get("title") if links else None
    return pywikibot.Page(english_site, title) if title else None


def get_pageviews(
    site: pywikibot.site.APISite,
    page: pywikibot.Page,
    start: date,
    end: date,
) -> tuple[int, int]:
    data = site.simple_request(
        action="query", prop="pageviews", titles=page.title(),
        pvipdays=60, pvipmetric="pageviews", formatversion=2,
    ).submit()
    pages = data.get("query", {}).get("pages", [])
    if not pages or "missing" in pages[0]:
        raise RuntimeError(f"Page not found by API: {page.title()}")
    daily = pages[0].get("pageviews")
    if not isinstance(daily, dict):
        raise RuntimeError("API response did not contain pageview data.")

    total = missing_days = 0
    current = start
    while current <= end:
        value = daily.get(current.isoformat())
        if value is None:
            missing_days += 1
        else:
            total += int(value)
        current += timedelta(days=1)
    return total, missing_days


def update_views(
    record: dict, site: pywikibot.site.APISite, page: pywikibot.Page,
    prefix: str, start: date, end: date, errors: list[str],
) -> None:
    try:
        total, missing_days = get_pageviews(site, page, start, end)
        record[f"{prefix}_pageviews_30d"] = total
        record[f"{prefix}_pageviews_unavailable_days"] = missing_days
        record[f"{prefix}_pageviews_start_date"] = start.isoformat()
        record[f"{prefix}_pageviews_end_date"] = end.isoformat()
        record[f"{prefix}_pageviews_updated_at"] = now_utc()
        note = f"; {missing_days} day(s) unavailable" if missing_days else ""
        print(f"  {prefix.title()} pageviews: {total:,}{note}")
    except Exception as exc:
        errors.append(f"{prefix} pageviews: {type(exc).__name__}: {exc}")
        print(f"  Could not retrieve {prefix} pageviews: {exc}")


def process_article(
    db: sqlite3.Connection,
    de_site: pywikibot.site.APISite,
    en_site: pywikibot.site.APISite,
    de_page: pywikibot.Page,
    start: date,
    end: date,
) -> None:
    record = load_record(db, de_page)
    errors: list[str] = []
    print(f"\n{de_page.title()}")

    try:
        record["german_text"] = de_page.get(get_redirect=True)
        record["german_text_saved_at"] = now_utc()
        print("  Retrieved German article text")
    except Exception as exc:
        errors.append(f"German text: {type(exc).__name__}: {exc}")
        print(f"  Could not retrieve German text: {exc}")

    # Distinguish “no counterpart exists” from “the lookup failed”.
    lookup_failed = False
    try:
        en_page = find_english_page(de_site, de_page, en_site)
    except Exception as exc:
        en_page, lookup_failed = None, True
        errors.append(f"English link: {type(exc).__name__}: {exc}")
        print(f"  Could not look up English counterpart: {exc}")

    if not lookup_failed and en_page is None:
        for field in ENGLISH_FIELDS:
            record[field] = None
        print("  No English counterpart linked from the German article")
    elif en_page is not None:
        new_title = en_page.title()
        if record.get("english_title") != new_title:
            # Avoid keeping the previous title's text/pageviews under a new title.
            for field in (
                "english_text", "english_text_saved_at", "english_pageviews_30d",
                "english_pageviews_unavailable_days", "english_pageviews_start_date",
                "english_pageviews_end_date", "english_pageviews_updated_at",
            ):
                record[field] = None
        record["english_title"] = new_title
        record["english_url"] = en_page.full_url()
        print(f"  English counterpart: {new_title}")
        try:
            record["english_text"] = en_page.get(get_redirect=True)
            record["english_text_saved_at"] = now_utc()
            print("  Retrieved English article text")
        except Exception as exc:
            errors.append(f"English text: {type(exc).__name__}: {exc}")
            print(f"  Could not retrieve English text: {exc}")

    update_views(record, de_site, de_page, "german", start, end, errors)
    if not lookup_failed and en_page is not None:
        update_views(record, en_site, en_page, "english", start, end, errors)

    record["last_checked_at"] = now_utc()
    record["last_error"] = " | ".join(errors)[:4000] if errors else None
    save_record(db, record)
    print("  Committed to SQLite")


def main() -> None:
    if (
        not isinstance(CATEGORY_DEPTH, int)
        or isinstance(CATEGORY_DEPTH, bool)
        or CATEGORY_DEPTH < 0
    ):
        raise ValueError("CATEGORY_DEPTH must be a non-negative integer.")

    de_site = pywikibot.Site("de", "wikipedia")
    en_site = pywikibot.Site("en", "wikipedia")
    login(de_site)
    login(en_site)

    category = pywikibot.Category(de_site, f"Kategorie:{CATEGORY_TITLE}")
    if not category.exists():
        raise RuntimeError(f"German Wikipedia category not found: {CATEGORY_TITLE}")
    pages = list(category.articles(recurse=CATEGORY_DEPTH, namespaces=[0]))
    print(f"\nCategory: {category.title()}")
    print(f"Category depth: {CATEGORY_DEPTH}")
    print(f"Found {len(pages)} article(s). Database: {DATABASE_FILE}")

    # Yesterday UTC and the 29 days preceding it: 30 complete UTC calendar days.
    end = datetime.now(timezone.utc).date() - timedelta(days=1)
    start = end - timedelta(days=PAGEVIEWS_DAYS - 1)
    print(f"Pageview period (UTC): {start} through {end}")

    db = sqlite3.connect(DATABASE_FILE)
    try:
        db.row_factory = sqlite3.Row
        initialise_database(db)
        for index, page in enumerate(pages, start=1):
            print(f"\n[{index}/{len(pages)}]", end=" ")
            # API errors are handled per field; fatal database errors stop the run.
            process_article(db, de_site, en_site, page, start, end)
    finally:
        db.close()

    print(f"\nFinished. Database saved to: {DATABASE_FILE}")


if __name__ == "__main__":
    main()
