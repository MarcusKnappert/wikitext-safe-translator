"""Resolve German Wikipedia's EU pesticide citation template."""

import json
import re
from functools import lru_cache
from pathlib import Path


EU_PESTICIDES_URL = (
    "https://ec.europa.eu/food/plant/pesticides/"
    "eu-pesticides-database/start/screen/active-substances"
)
MAPPING_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "psm_verz_eu_mapping.json"
)


@lru_cache(maxsize=1)
def load_psm_eu_mapping() -> dict[str, str]:
    """Load the checked-in EU-name-to-ID snapshot."""
    with MAPPING_PATH.open(encoding="utf-8") as mapping_file:
        data = json.load(mapping_file)
    entries = data.get("entries")
    if not isinstance(entries, dict) or not entries:
        raise ValueError(f"Invalid or empty PSM-Verz EU mapping: {MAPPING_PATH}")
    return {name.casefold(): str(substance_id) for name, substance_id in entries.items()}


def _parameter_value(template, parameter_name: str) -> str:
    for parameter in template.params:
        if str(parameter.name).strip().casefold() == parameter_name.casefold():
            return str(parameter.value).strip()
    return ""


def render_psm_verz_as_cite_web(template, mapping=None) -> str | None:
    """Render the EU database entry as an English Wikipedia Cite web template."""
    substance = _parameter_value(template, "EU")
    if not substance:
        return None

    if substance.casefold() == "db":
        url = EU_PESTICIDES_URL
        title = "EU Pesticides Database"
    elif re.fullmatch(r"\d+", substance):
        url = f"{EU_PESTICIDES_URL}/details/{substance}"
        title = f"EU Pesticides Database Active substance ID: {substance}"
    else:
        if mapping is None:
            mapping = load_psm_eu_mapping()
        try:
            substance_id = mapping[substance.casefold()]
        except KeyError as error:
            raise ValueError(
                f"Unknown EU pesticide name in PSM-Verz template: {substance!r}"
            ) from error
        url = f"{EU_PESTICIDES_URL}/details/{substance_id}"
        title = f"EU Pesticides Database Active substance: {substance}"

    access_date = _parameter_value(template, "Abruf")
    access_date_parameter = f" |access-date={access_date}" if access_date else ""
    return (
        f"{{{{Cite web |title={title} "
        f"|url={url}{access_date_parameter} |website=ec.europa.eu}}}}"
    )
