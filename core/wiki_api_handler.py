# wiki_api_handler.py

import requests
from config import BLACKLIST_DE, BLACKLIST_EN, USER_AGENT

def get_wiki_data(title, lang='de'):
    """Fetches wikitext, English title, and raw German categories."""
    url = f"https://{lang}.wikipedia.org/w/api.php"
    params = {
        "action": "query",
        "prop": "revisions|langlinks|categories",
        "titles": title,
        "rvprop": "content",
        "lllang": "en",
        "cllimit": "max",
        "format": "json"
    }
    
    res = requests.get(url, params=params, headers={"User-Agent": USER_AGENT}).json()
    pages = res.get("query", {}).get("pages", {})
    page_id = next(iter(pages))
    
    if page_id == "-1":
        return None, None, []
    
    page = pages[page_id]
    text = page.get("revisions", [{}])[0].get("*", "")
    en_title = page.get("langlinks", [{}])[0].get("*", None) if "langlinks" in page else None
    categories = [c["title"] for c in page.get("categories", [])]
    
    return text, en_title, categories

def render_wikitext(title: str, text: str) -> str:
    """Render wikitext through the English Wikipedia Action API."""
    url = "https://en.wikipedia.org/w/api.php"
    params = {
        "action": "parse",
        "text": text,
        "title": title,
        "contentmodel": "wikitext",
        "prop": "text|categories|links|templates|externallinks",
        "format": "json",
        "formatversion": 2,
    }

    response = requests.post(
        url,
        data=params,
        headers={"User-Agent": USER_AGENT},
        timeout=30,
    )
    response.raise_for_status()
    result = response.json()

    if not isinstance(result, dict):
        raise ValueError("MediaWiki parse API response was not a JSON object.")

    if "error" in result:
        error = result["error"]
        message = error.get("info", error) if isinstance(error, dict) else error
        raise RuntimeError(f"MediaWiki parse API error: {message}")

    parsed = result.get("parse")
    if not isinstance(parsed, dict) or not isinstance(parsed.get("text"), str):
        raise ValueError("MediaWiki parse API response did not contain rendered HTML.")
    return parsed["text"]


def get_english_category_equivalent(category_title, depth=0, max_depth=2):
    """Recursively finds an English equivalent for a German category."""
    if depth > max_depth or category_title in BLACKLIST_DE:
        return None

    url = "https://de.wikipedia.org/w/api.php"
    params = {
        "action": "query",
        "prop": "langlinks|categories",
        "titles": category_title,
        "lllang": "en",
        "format": "json"
    }
    
    res = requests.get(url, params=params, headers={"User-Agent": USER_AGENT}).json()
    pages = res.get("query", {}).get("pages", {})
    page_id = next(iter(pages))
    
    if page_id == "-1": return None
    page = pages[page_id]

    # 1. Check for direct English link
    if "langlinks" in page:
        en_cat = page["langlinks"][0]["*"]
        if en_cat not in BLACKLIST_EN:
            return en_cat

    # 2. If no link, climb to parent categories
    if "categories" in page:
        for parent in page["categories"]:
            found = get_english_category_equivalent(parent["title"], depth + 1, max_depth)
            if found: return found
            
    return None

def fetch_mapped_categories(german_categories):
    """Takes a list of DE categories and returns unique EN equivalents."""
    en_categories = set()
    for cat in german_categories:
        equivalent = get_english_category_equivalent(cat)
        if equivalent:
            en_categories.add(equivalent)
    return sorted(list(en_categories))