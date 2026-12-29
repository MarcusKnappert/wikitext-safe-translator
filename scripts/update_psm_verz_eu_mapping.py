#!/usr/bin/env python3
"""Refresh the local name-to-ID snapshot from German Wikipedia."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen


SOURCE_URL = (
    "https://de.wikipedia.org/w/index.php?"
    "title=Vorlage%3APSM-Verz%2FEU&action=raw"
)
OUTPUT_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "psm_verz_eu_mapping.json"
)
MAPPING_ROW = re.compile(
    r"^\|\s*(\d+)\s*\|\s*(.*?)\s*=\s*(\d+)\s+#\s+.*$"
)


def fetch_mapping() -> dict[str, str]:
    request = Request(
        SOURCE_URL,
        headers={"User-Agent": "WikitextSafeTranslator/1.0 (PSM mapping refresh)"},
    )
    with urlopen(request, timeout=30) as response:
        source = response.read().decode("utf-8")

    entries = {}
    for line in source.splitlines():
        match = MAPPING_ROW.match(line)
        if not match:
            continue
        left_id, name, right_id = match.groups()
        if left_id != right_id:
            raise ValueError(f"Conflicting ID in mapping row: {line}")
        if name in entries and entries[name] != left_id:
            raise ValueError(f"Duplicate substance name with different IDs: {name}")
        entries[name] = left_id

    if not entries:
        raise ValueError("No substance mappings found in the Wikipedia template.")
    return entries


def main() -> None:
    entries = fetch_mapping()
    data = {
        "source": SOURCE_URL,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "entries": entries,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Saved {len(entries)} EU pesticide mappings to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
