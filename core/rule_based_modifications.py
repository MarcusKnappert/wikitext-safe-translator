"""
rule_based_modifications.py




HIER NOCH EINMAL ÜBERPRÜFEN, OB DER AI-TEXT UNTEN MEINEN TEXT VOLLSTÄNDIG ABDECKT. FALLS JA: AI-TEXT eventuell noch verkürzen, aber auf jeden Fall meinen Text löschen.


* in der Pipeline calle ich eine Funktion `rule_based_modifications`. 
* In `rule_based_modifications` wird zunächst vielleicht der `use_mwparserfromh` aufgerufen - am Anfang ist der Code noch am kontrollierbarste. Die `use_mwparserfromh` called dann die jeweiligen Templates wie `template_infobox_chemikalie` oder `vorlage_substanzinfo`. Die ganze Zeit habe ich dann keinen String, sondern etwas geparstes. 
* Anschließend called `rule_based_modifications` dann `regex_modifications`. Solche modifications werde ich bestimmt auch noch benötigen - wobei ich alle Regex-Modifikationen entfernen sollte, die den Job übernehmen, den jetzt der mwparserfromh übernimmt. 



WICHTIG ERGÄNZEN: Wir lassen mwparser zuerst laufen, da er sehr spezifisch ist. Ich vermute, dass das Ergebnis dadurch am stärksten deterministisch ist.


Architectural decision
-----------------------
This module unifies all deterministic, rule-based preprocessing steps
that occur before placeholder protection and AI translation.

Rationale:
mwparserfromhell is a lightweight and intuitive library for working
with Wikipedia markup. It allows structured access to templates and
parameters (e.g., template.get("eggs").value) without complex wrappers
or helper functions. Since such operations are already concise and
self-explanatory, no additional abstraction layer is needed.

The design goal is to separate two levels of rule-based logic:
1. Structured parsing (via mwparserfromhell)
   - Future template-level edits can be implemented here, e.g.:
     `template_infobox_chemikalie`, `vorlage_substanzinfo`, etc.
   - The text remains parsed (as Wikicode) throughout this phase.
2. Pattern-based cleanup (via regex)
   - Handles all static replacements that do not require structured parsing.
   - Over time, regex rules duplicating mwparserfromhell functionality
     should be removed for clarity and maintainability.

Execution order:
    text = use_mwparserfromh(text)
    text = regex_modifications(text)
    return text

This design keeps preprocessing deterministic, modular, and easy to extend.

Sigma-Aldrich templates convert German positional and named parameters to the
English template's `id`, `name`, and `access-date` parameters.
"""


import re
import logging
from datetime import date
from html.parser import HTMLParser
from typing import Iterable, Tuple, Dict
from urllib.parse import quote
import xml.etree.ElementTree as ET
import mwparserfromhell as mwparser
import requests
from core.psm_verz import render_psm_verz_as_cite_web

logger = logging.getLogger(__name__)

# --- DEFAULT REPLACEMENTS (Merged from c_replacements.py) ---
image_replacements = [
    (r'\[\[Datei:', '[[File:'),
    (r'\|mini\s*\|', '|thumb|'),
]

continuous_text_replacements = [
    (r'<blockquote>', ''),
    (r'</blockquote>', ''),
    (r'\[\[Kategorie:Stoffgruppe\]\]', ''),
    (r'== Einzelnachweise ==', '== References =='),
    (r'\[\[Kategorie:(.*?)\]\]', ''),  
    (r'\{\{SORTIERUNG:(.*?)\}\}', ''),  
]

link_cleanup_replacements = [
    (r'\[\[([\w\s-]+)\|.*?\]\]|\[\[([\w\s-]+)\]\]', '[[\\1\\2]]'),
    ]

DEFAULT_REPLACEMENTS = (
    image_replacements +
    continuous_text_replacements +
    link_cleanup_replacements
)

# Dictionary for month conversion
MONTH_MAP = {
    "01": "January", "02": "February", "03": "March", "04": "April",
    "05": "May", "06": "June", "07": "July", "08": "August",
    "09": "September", "10": "October", "11": "November", "12": "December"
}

# -----------------------------------------
# Reference Management Helpers
# -----------------------------------------

def harvest_full_references(wikicode) -> Dict[str, mwparser.nodes.tag.Tag]:
    """
    Scans all templates and finds full <ref name="..."> content </ref> definitions
    inside their parameters.
    """
    ref_library = {}
    for template in wikicode.filter_templates():
        # A Template itself can't be filtered for tags, but its parameters can.
        for param in template.params:
            for tag in param.value.filter_tags(matches="ref"):
                if tag.has("name") and not tag.self_closing:
                    name = str(tag.get("name").value).strip().strip('"')
                    ref_library[name] = tag
    return ref_library

def restore_orphaned_references(wikicode, ref_library: Dict[str, mwparser.nodes.tag.Tag]):
    """
    Checks if any named references are now 'orphaned' (only self-closing tags left).
    If an orphan is found and we have the content in our library, 
    promote the first occurrence to a full definition.
    """
    # 1. Identify which names currently have at least one full definition in the body
    active_definitions = set()
    all_refs = wikicode.filter_tags(matches="ref")
    
    for tag in all_refs:
        if tag.has("name") and not tag.self_closing:
            name = str(tag.get("name").value).strip().strip('"')
            active_definitions.add(name)

    # 2. Find self-closing tags that lack a definition
    for name, saved_tag in ref_library.items():
        if name not in active_definitions:
            # Look for the first self-closing tag with this name to "promote"
            for tag in all_refs:
                if tag.has("name"):
                    current_name = str(tag.get("name").value).strip().strip('"')
                    if current_name == name and tag.self_closing:
                        # Convert self-closing to full definition
                        tag.self_closing = False
                        tag.contents = saved_tag.contents
                        logger.info(f"Promoted orphaned reference: {name}")
                        # Mark as active so we don't define it twice
                        active_definitions.add(name)
                        break


class _EliTitleParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._candidates = []
        self._active_tag = None
        self._active_rank = None
        self._active_parts = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "meta":
            key = attributes.get("name", "").casefold()
            property_name = attributes.get("property", "").casefold()
            if key in {"dc.title", "dcterms.title"}:
                rank = 1
            elif property_name == "og:title":
                rank = 2
            else:
                rank = None
            content = attributes.get("content", "").strip()
            if rank and content:
                self._candidates.append((rank, content))
            return

        if self._active_tag is not None:
            return

        classes = set(attributes.get("class", "").casefold().split())
        if "eli-main-title" in classes or "title-oj" in classes:
            self._active_tag = tag
            self._active_rank = 1
            self._active_parts = []
        elif tag == "h1":
            self._active_tag = tag
            self._active_rank = 3
            self._active_parts = []

    def handle_endtag(self, tag):
        if self._active_tag == tag:
            title = " ".join("".join(self._active_parts).split())
            if title:
                self._candidates.append((self._active_rank, title))
            self._active_tag = None
            self._active_rank = None
            self._active_parts = []

    def handle_data(self, data):
        if self._active_tag is not None:
            self._active_parts.append(data)

    def title(self):
        return min(self._candidates, default=(None, ""))[1]


def _cellar_celex_url(
    eli_type: str, year: str, number: str, konsolidiert: str
) -> str | None:
    celex_type = "L" if eli_type == "dir" else "R"
    if konsolidiert:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", konsolidiert):
            return None
        date_id = konsolidiert.replace("-", "")
        celex_id = f"0{year}{celex_type}{number.zfill(4)}-{date_id}"
    else:
        celex_id = f"3{year}{celex_type}{number.zfill(4)}"
    return f"https://publications.europa.eu/resource/celex/{celex_id}.ENG"


def _title_from_cellar_xml(xml_text: str) -> str:
    root = ET.fromstring(xml_text)
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] == "expression_title":
            title = " ".join("".join(element.itertext()).split())
            if title:
                return title
    return ""


def _fetch_eu_eli_title(url: str, cellar_url: str | None = None) -> str:
    direct_error = None
    try:
        response = requests.get(
            url,
            headers={"User-Agent": "WikitextSafeTranslator/1.0"},
            timeout=15,
        )
        response.raise_for_status()
    except requests.RequestException as error:
        direct_error = error
    else:
        parser = _EliTitleParser()
        parser.feed(response.text)
        title = parser.title()
        if len(title) >= 5:
            return title
        try:
            title = _title_from_cellar_xml(response.text)
        except ET.ParseError:
            title = ""
        if len(title) >= 5:
            return title

    if cellar_url:
        try:
            response = requests.get(
                cellar_url,
                headers={"User-Agent": "WikitextSafeTranslator/1.0"},
                timeout=15,
            )
            response.raise_for_status()
            title = _title_from_cellar_xml(response.text)
            if len(title) >= 5:
                return title
        except (requests.RequestException, ET.ParseError) as error:
            logger.warning(
                "Could not retrieve EU legal act title from official metadata %s: %s",
                cellar_url,
                error,
            )

    if direct_error:
        logger.warning(
            "Could not retrieve EU legal act title from %s: %s", url, direct_error
        )
    else:
        logger.warning("No usable EU legal act title found at %s", url)
    return ""


def _cellar_oj_expression_url(
    series: str, year: str, issue: str, first_page: str
) -> str:
    series = series.upper()
    if (
        not re.fullmatch(r"[A-Z]", series)
        or not re.fullmatch(r"\d{4}", year)
        or not re.fullmatch(r"\d{1,3}", issue)
        or (first_page and not re.fullmatch(r"\d{1,4}", first_page))
    ):
        return ""

    page = first_page.zfill(4) if first_page else "0001"
    # CELLAR uses the R path segment for the Official Journal document resource.
    return (
        f"https://publications.europa.eu/resource/oj/JO{series}_"
        f"{year}_{issue}_R_{page}_01.ENG"
    )


def _convert_eu_legal_act(
    template, expected_name: str, eli_type: str | None, add_oj: bool
) -> bool:
    if not template.name.matches(expected_name):
        return False

    year = None
    number = None
    titel = ""
    konsolidiert = ""
    abruf = ""

    # 1. Parse all parameters robustly (case-insensitive for named parameters)
    for p in template.params:
        if not p.showkey:
            # Positional parameter (e.g. 2000, 60)
            val = str(p.value).strip()
            if val.isdigit():
                if year is None and 1950 <= int(val) <= 2050:
                    year = val
                elif number is None:
                    number = val
        else:
            # Named parameter - force lowercase and strip whitespace to guarantee a match
            name_clean = str(p.name).strip().lower()
            if name_clean == "titel":
                titel = str(p.value).strip()
            elif name_clean == "konsolidiert":
                konsolidiert = str(p.value).strip()
            elif name_clean == "abruf":
                abruf = str(p.value).strip()

    template.name = "Citation"
    for param in list(template.params):
        template.remove(param)

    title = titel
    url = ""
    title_resolved = False
    if year and number and eli_type:
        url = f"http://data.europa.eu/eli/{eli_type}/{year}/{number}"
        if konsolidiert:
            url = f"{url}/{konsolidiert}"
        elif add_oj:
            url = f"{url}/oj"
        cellar_url = _cellar_celex_url(eli_type, year, number, konsolidiert)
        fetched_title = _fetch_eu_eli_title(url, cellar_url)
        title = fetched_title or title
        title_resolved = bool(fetched_title)

    if title:
        template.add("title", title)
    if konsolidiert:
        template.add("date", konsolidiert)
    if url:
        template.add("url", url)
    if abruf:
        template.add("access-date", abruf)

    template.add("language", "en")
    return title_resolved


def template_eu_richtlinie(template) -> bool:
    """Convert {{EU-Richtlinie}} to an English Citation with an ELI link."""
    return _convert_eu_legal_act(
        template, "EU-Richtlinie", "dir", add_oj=False
    )


EU_REGULATION_ELI_TYPES = {
    "verordnung": "reg",
    "durchführungsverordnung": "reg_impl",
    "delegierte verordnung": "reg_del",
}


def template_eu_verordnung(template) -> bool:
    """Convert supported {{EU-Verordnung}} types to English ELI citations."""
    if not template.name.matches("EU-Verordnung"):
        return False

    typ = str(template.get("typ").value).strip().casefold() if template.has("typ") else ""
    eli_type = EU_REGULATION_ELI_TYPES.get(typ or "verordnung")
    if eli_type is None:
        logger.warning(
            "Unsupported EU-Verordnung type %r; no ELI URL will be added", typ
        )
        return _convert_eu_legal_act(
            template, "EU-Verordnung", None, add_oj=True
        )
    return _convert_eu_legal_act(
        template,
        "EU-Verordnung",
        eli_type,
        add_oj=True,
    )

# -----------------------------------------
# Template Helper: EUR-Lex-Rechtsakt
# -----------------------------------------

def template_eur_lex_rechtsakt(template) -> bool:
    """
    Converts {{EUR-Lex-Rechtsakt}} to an English {{Citation}}.
    """
    if not template.name.matches("EUR-Lex-Rechtsakt"):
        return False

    reihe = str(template.get("reihe").value).strip() if template.has("reihe") else "L"
    jahr = str(template.get("jahr").value).strip() if template.has("jahr") else ""
    amtsblattnummer = str(template.get("amtsblattnummer").value).strip() if template.has("amtsblattnummer") else ""
    anfangsseite = str(template.get("anfangsseite").value).strip() if template.has("anfangsseite") else ""
    titel = str(template.get("titel").value).strip() if template.has("titel") else ""

    padded_page = anfangsseite.zfill(4) if anfangsseite else "0001"
    oj_id = f"OJ.{reihe}_.{jahr}.{amtsblattnummer}.01.{padded_page}.01.ENG"
    title_url = _cellar_oj_expression_url(
        reihe, jahr, amtsblattnummer, anfangsseite
    )
    fetched_title = _fetch_eu_eli_title(title_url) if title_url else ""
    titel = fetched_title or titel
    eur_lex_url = (
        "https://eur-lex.europa.eu/legal-content/EN/ALL/"
        f"?uri=uriserv:{quote(oj_id, safe='')}"
    )

    template.name = "Citation"
    for param in list(template.params):
        template.remove(param)

    if titel:
        template.add("title", titel)
    template.add("url", eur_lex_url)
    if jahr:
        template.add("date", jahr)
    template.add("language", "en")
    return bool(fetched_title)


def _convert_eu_legal_act_refs(wikicode):
    for ref_tag in wikicode.filter_tags(matches="ref"):
        templates = list(ref_tag.contents.filter_templates())
        if len(templates) != 1:
            continue
        template = templates[0]
        if template.name.matches("EUR-Lex-Rechtsakt"):
            title_resolved = template_eur_lex_rechtsakt(template)
        elif template.name.matches("EU-Richtlinie"):
            title_resolved = template_eu_richtlinie(template)
        elif template.name.matches("EU-Verordnung"):
            title_resolved = template_eu_verordnung(template)
        else:
            continue

        if title_resolved:
            contents = str(ref_tag.contents)
            citation = str(template)
            citation_position = contents.find(citation)
            if citation_position < 0:
                continue
            suffix = contents[citation_position + len(citation):].strip()
            trailing_punctuation = suffix if suffix in {".", ",", ";", ":", "!", "?"} else ""
            ref_tag.contents = mwparser.parse(citation + trailing_punctuation)

# -----------------------------------------
# Template Helper: Literatur
# -----------------------------------------
def template_literatur(template):
    """
    Refines the 'Datum' parameter in {{Literatur}}.
    Transforms '2012-06' -> 'June 2012'. The format of the German Wikipedia '2012-06' raises without transformation the error {{citation}}: Check date values in: |date= (help). 
    """
    if not template.name.matches("Literatur"):
        return

    if template.has("Datum"):
        # Get the value and strip whitespace for checking
        date_node = template.get("Datum").value
        date_val = str(date_node).strip()
        
        # Regex for YYYY-MM format (4 digits, dash, 2 digits)
        # ^ and $ ensure we don't match if there's extra text like "2012-06-15"
        match = re.match(r"^(\d{4})-(\d{2})$", date_val)
        
        if match:
            year, month_num = match.groups()
            month_name = MONTH_MAP.get(month_num)
            
            if month_name:
                new_date_str = f"{month_name} {year}"
                # template.add updates the parameter if it exists
                template.add("Datum", new_date_str)

# -----------------------------------------
# Template Helper: Patent
# -----------------------------------------

def template_patent(template):
    """
    Translates {{Patent}} to {{Cite patent}} and renames parameters.
    """
    if not template.name.matches("Patent"):
        return

    # 1. Rename the template itself
    template.name = "Cite patent"

    # 2. Parameter mapping (German -> English)
    param_mapping = {
        "land": "country",
        "v-nr": "number",
        "titel": "title",
        "v-datum": "pubdate",
        "anmelder": "assign",
        "erfinder": "invent1",
        "a-datum": "fdate"
    }

    for param in list(template.params):
        name = str(param.name).strip().lower()
        
        # Remove unwanted parameters
        if name in ("code", "db"):
            template.remove(param)
            continue
        
        # Rename parameters based on mapping
        if name in param_mapping:
            param.name = param_mapping[name]

# -----------------------------------------
# Template Helper: CASRN
# -----------------------------------------

def template_casrn(template):
    """
    Translates {{CASRN|...}} to {{CAS|...}} and finds the CAS number 
    among all parameters using a regex pattern (digits and dashes). 
    Removes all other parameters such as Wikidata Q-IDs.
    """
    if not template.name.matches("CASRN"):
        return
    
    cas_number = None

    # Find the parameter that consists only of digits and dashes
    for param in template.params:
        val = str(param.value).strip()
        if re.match(r'^[\d\-]+$', val):
            cas_number = val
            break
            
    template.name = "CAS"
    
    # Remove all existing parameters
    for param in list(template.params):
        template.remove(param)
        
    # Re-add only the identified CAS number as the first parameter
    if cas_number:
        template.add(1, cas_number)

# -----------------------------------------
# Template Helper: Webarchiv
# -----------------------------------------

def template_webarchiv(template):
    """Convert the German Webarchiv parameters to the English Webarchive format."""
    if str(template.name).strip().lower() != "webarchiv":
        return

    def parameter_value(name):
        return str(template.get(name).value).strip() if template.has(name) else ""

    def snapshot_date(value):
        match = re.match(r"^(\d{4})[.-]?(\d{2})[.-]?(\d{2})", value)
        if not match:
            return ""
        try:
            return date(*(int(part) for part in match.groups())).isoformat()
        except ValueError:
            return ""

    source_url = parameter_value("url")
    archive_modes = {
        "wayback": parameter_value("wayback"),
        "webciteID": parameter_value("webciteID"),
        "archive-today": parameter_value("archive-today"),
        "archive-is": parameter_value("archive-is"),
        "archiv-url": parameter_value("archiv-url"),
    }
    active_modes = [(mode, value) for mode, value in archive_modes.items() if value]

    if len(active_modes) != 1:
        logger.warning(
            "Webarchiv template must specify exactly one archive mode; "
            "leaving it unchanged: %s",
            template,
        )
        return

    if not source_url:
        logger.warning("Webarchiv template has no original URL; leaving it unchanged: %s", template)
        return

    mode, archive_id = active_modes[0]
    archive_date = ""

    if mode == "wayback":
        archive_url = f"https://web.archive.org/web/{archive_id}/{source_url}"
        archive_date = snapshot_date(archive_id)
    elif mode == "webciteID":
        archive_url = (
            f"https://www.webcitation.org/{archive_id}"
            f"?url={quote(source_url, safe=':/')}"
        )
    elif mode in ("archive-today", "archive-is"):
        archive_url = f"https://archive.today/{archive_id}/{source_url}"
        archive_date = snapshot_date(archive_id)
    else:
        archive_url = archive_id
        archive_date = parameter_value("archiv-datum")

    title = parameter_value("text")

    template.name = "Webarchive"
    for param in list(template.params):
        template.remove(param)

    template.add("url", archive_url)
    if archive_date:
        template.add("date", archive_date)
    if title:
        template.add("title", title)

# -----------------------------------------
# Template Helper: Gestis
# -----------------------------------------

def template_gestis(template):
    """
    Removes the 'Abruf' / 'abruf' parameter from {{Gestis}} / {{GESTIS}}.
    """
    if str(template.name).strip().lower() != "gestis":
        return

    if template.has("Abruf"):
        template.remove("Abruf")
    elif template.has("abruf"):
        template.remove("abruf")

# -----------------------------------------
# Template Helper: RömppOnline
# -----------------------------------------

def template_rompp_online(template):
    """Rename RömppOnline's German Abruf parameter to Datum."""
    if str(template.name).strip().casefold() != "römpponline":
        return

    has_datum = any(
        param.showkey and str(param.name).strip().casefold() == "datum"
        for param in template.params
    )
    for param in list(template.params):
        if not param.showkey:
            continue
        name = str(param.name).strip().casefold()
        if name == "abruf":
            if has_datum:
                template.remove(param)
            else:
                param.name = "Datum"
                has_datum = True

# -----------------------------------------
# Template Helper: Sigma-Aldrich
# -----------------------------------------

def template_sigma_aldrich(template):
    """Convert German Sigma-Aldrich parameters to the English template format."""
    if not template.name.matches("Sigma-Aldrich"):
        return

    parameter_names = {
        "1": "1",
        "2": "id",
        "id": "id",
        "name": "name",
        "abruf": "access-date",
        "accessdate": "access-date",
        "access-date": "access-date",
    }
    positional_count = 0

    for param in list(template.params):
        if not param.showkey:
            positional_count += 1
            if positional_count == 1:
                continue
            if positional_count == 2:
                param.name = "id"
                param.showkey = True
                continue
        else:
            target_name = parameter_names.get(str(param.name).strip().lower())
            if target_name is not None:
                param.name = target_name
                continue

        template.remove(param)

# -----------------------------------------
# Template Helper: Raumgruppe
# -----------------------------------------

'''
See: https://de.wikipedia.org/wiki/Vorlage:Raumgruppe and https://en.wikipedia.org/wiki/Space_group#Table_of_space_groups_in_3_dimensions 
'''

SPACE_GROUPS = {
    # number: (German input symbol, English formatted symbol)

    1: ("P1", "P1"),
    2: ("P-1", "P{{overline|1}}"),
    3: ("P2", "P2"),
    4: ("P21", "P2{{sub|1}}"),
    5: ("C2", "C2"),
    6: ("Pm", "Pm"),
    7: ("Pc", "Pc"),
    8: ("Cm", "Cm"),
    9: ("Cc", "Cc"),
    10: ("P2/m", "P2/m"),
    11: ("P21/m", "P2{{sub|1}}/m"),
    12: ("C2/m", "C2/m"),
    13: ("P2/c", "P2/c"),
    14: ("P21/c", "P2{{sub|1}}/c"),
    15: ("C2/c", "C2/c"),

    16: ("P222", "P222"),
    17: ("P2221", "P222{{sub|1}}"),
    18: ("P21212", "P2{{sub|1}}2{{sub|1}}2"),
    19: ("P212121", "P2{{sub|1}}2{{sub|1}}2{{sub|1}}"),
    20: ("C2221", "C222{{sub|1}}"),
    21: ("C222", "C222"),
    22: ("F222", "F222"),
    23: ("I222", "I222"),
    24: ("I212121", "I2{{sub|1}}2{{sub|1}}2{{sub|1}}"),

    25: ("Pmm2", "Pmm2"),
    26: ("Pmc21", "Pmc2{{sub|1}}"),
    27: ("Pcc2", "Pcc2"),
    28: ("Pma2", "Pma2"),
    29: ("Pca21", "Pca2{{sub|1}}"),
    30: ("Pnc2", "Pnc2"),
    31: ("Pmn21", "Pmn2{{sub|1}}"),
    32: ("Pba2", "Pba2"),
    33: ("Pna21", "Pna2{{sub|1}}"),
    34: ("Pnn2", "Pnn2"),
    35: ("Cmm2", "Cmm2"),
    36: ("Cmc21", "Cmc2{{sub|1}}"),
    37: ("Ccc2", "Ccc2"),
    38: ("Amm2", "Amm2"),
    39: ("Aem2", "Aem2"),
    40: ("Ama2", "Ama2"),
    41: ("Aea2", "Aea2"),
    42: ("Fmm2", "Fmm2"),
    43: ("Fdd2", "Fdd2"),
    44: ("Imm2", "Imm2"),
    45: ("Iba2", "Iba2"),
    46: ("Ima2", "Ima2"),

    47: ("Pmmm", "Pmmm"),
    48: ("Pnnn", "Pnnn"),
    49: ("Pccm", "Pccm"),
    50: ("Pban", "Pban"),
    51: ("Pmma", "Pmma"),
    52: ("Pnna", "Pnna"),
    53: ("Pmna", "Pmna"),
    54: ("Pcca", "Pcca"),
    55: ("Pbam", "Pbam"),
    56: ("Pccn", "Pccn"),
    57: ("Pbcm", "Pbcm"),
    58: ("Pnnm", "Pnnm"),
    59: ("Pmmn", "Pmmn"),
    60: ("Pbcn", "Pbcn"),
    61: ("Pbca", "Pbca"),
    62: ("Pnma", "Pnma"),
    63: ("Cmcm", "Cmcm"),
    64: ("Cmce", "Cmce"),
    65: ("Cmmm", "Cmmm"),
    66: ("Cccm", "Cccm"),
    67: ("Cmme", "Cmme"),
    68: ("Ccce", "Ccce"),
    69: ("Fmmm", "Fmmm"),
    70: ("Fddd", "Fddd"),
    71: ("Immm", "Immm"),
    72: ("Ibam", "Ibam"),
    73: ("Ibca", "Ibca"),
    74: ("Imma", "Imma"),

    75: ("P4", "P4"),
    76: ("P41", "P4{{sub|1}}"),
    77: ("P42", "P4{{sub|2}}"),
    78: ("P43", "P4{{sub|3}}"),
    79: ("I4", "I4"),
    80: ("I41", "I4{{sub|1}}"),

    81: ("P-4", "P{{overline|4}}"),
    82: ("I-4", "I{{overline|4}}"),

    83: ("P4/m", "P4/m"),
    84: ("P42/m", "P4{{sub|2}}/m"),
    85: ("P4/n", "P4/n"),
    86: ("P42/n", "P4{{sub|2}}/n"),
    87: ("I4/m", "I4/m"),
    88: ("I41/a", "I4{{sub|1}}/a"),

    89: ("P422", "P422"),
    90: ("P4212", "P4{{sub|2}}12"),
    91: ("P4122", "P4{{sub|1}}22"),
    92: ("P41212", "P4{{sub|1}}2{{sub|1}}2"),
    93: ("P4222", "P4{{sub|2}}22"),
    94: ("P42212", "P4{{sub|2}}2{{sub|1}}2"),
    95: ("P4322", "P4{{sub|3}}22"),
    96: ("P43212", "P4{{sub|3}}2{{sub|1}}2"),
    97: ("I422", "I422"),
    98: ("I4122", "I4{{sub|1}}22"),

    99: ("P4mm", "P4mm"),
    100: ("P4bm", "P4bm"),
    101: ("P42cm", "P4{{sub|2}}cm"),
    102: ("P42nm", "P4{{sub|2}}nm"),
    103: ("P4cc", "P4cc"),
    104: ("P4nc", "P4nc"),
    105: ("P42mc", "P4{{sub|2}}mc"),
    106: ("P42bc", "P4{{sub|2}}bc"),
    107: ("I4mm", "I4mm"),
    108: ("I4cm", "I4cm"),
    109: ("I41md", "I4{{sub|1}}md"),
    110: ("I41cd", "I4{{sub|1}}cd"),

    111: ("P-42m", "P{{overline|4}}2m"),
    112: ("P-42c", "P{{overline|4}}2c"),
    113: ("P-421m", "P{{overline|4}}2{{sub|1}}m"),
    114: ("P-421c", "P{{overline|4}}2{{sub|1}}c"),
    115: ("P-4m2", "P{{overline|4}}m2"),
    116: ("P-4c2", "P{{overline|4}}c2"),
    117: ("P-4b2", "P{{overline|4}}b2"),
    118: ("P-4n2", "P{{overline|4}}n2"),
    119: ("I-4m2", "I{{overline|4}}m2"),
    120: ("I-4c2", "I{{overline|4}}c2"),
    121: ("I-42m", "I{{overline|4}}2m"),
    122: ("I-42d", "I{{overline|4}}2d"),

    123: ("P4/mmm", "P4/mmm"),
    124: ("P4/mcc", "P4/mcc"),
    125: ("P4/nbm", "P4/nbm"),
    126: ("P4/nnc", "P4/nnc"),
    127: ("P4/mbm", "P4/mbm"),
    128: ("P4/mnc", "P4/mnc"),
    129: ("P4/nmm", "P4/nmm"),
    130: ("P4/ncc", "P4/ncc"),
    131: ("P42/mmc", "P4{{sub|2}}/mmc"),
    132: ("P42/mcm", "P4{{sub|2}}/mcm"),
    133: ("P42/nbc", "P4{{sub|2}}/nbc"),
    134: ("P42/nnm", "P4{{sub|2}}/nnm"),
    135: ("P42/mbc", "P4{{sub|2}}/mbc"),
    136: ("P42/mnm", "P4{{sub|2}}/mnm"),
    137: ("P42/nmc", "P4{{sub|2}}/nmc"),
    138: ("P42/ncm", "P4{{sub|2}}/ncm"),
    139: ("I4/mmm", "I4/mmm"),
    140: ("I4/mcm", "I4/mcm"),
    141: ("I41/amd", "I4{{sub|1}}/amd"),
    142: ("I41/acd", "I4{{sub|1}}/acd"),

    143: ("P3", "P3"),
    144: ("P31", "P3{{sub|1}}"),
    145: ("P32", "P3{{sub|2}}"),
    146: ("R3", "R3"),

    147: ("P-3", "P{{overline|3}}"),
    148: ("R-3", "R{{overline|3}}"),

    149: ("P312", "P312"),
    150: ("P321", "P321"),
    151: ("P3112", "P3{{sub|1}}12"),
    152: ("P3121", "P3{{sub|1}}21"),
    153: ("P3212", "P3{{sub|2}}12"),
    154: ("P3221", "P3{{sub|2}}21"),
    155: ("R32", "R32"),

    156: ("P3m1", "P3m1"),
    157: ("P31m", "P3{{sub|1}}m"),
    158: ("P3c1", "P3c1"),
    159: ("P31c", "P3{{sub|1}}c"),
    160: ("R3m", "R3m"),
    161: ("R3c", "R3c"),

    162: ("P-31m", "P{{overline|3}}1m"),
    163: ("P-31c", "P{{overline|3}}1c"),
    164: ("P-3m1", "P{{overline|3}}m1"),
    165: ("P-3c1", "P{{overline|3}}c1"),
    166: ("R-3m", "R{{overline|3}}m"),
    167: ("R-3c", "R{{overline|3}}c"),

    168: ("P6", "P6"),
    169: ("P61", "P6{{sub|1}}"),
    170: ("P65", "P6{{sub|5}}"),
    171: ("P62", "P6{{sub|2}}"),
    172: ("P64", "P6{{sub|4}}"),
    173: ("P63", "P6{{sub|3}}"),

    174: ("P-6", "P{{overline|6}}"),
    175: ("P6/m", "P6/m"),
    176: ("P63/m", "P6{{sub|3}}/m"),

    177: ("P622", "P622"),
    178: ("P6122", "P6{{sub|1}}22"),
    179: ("P6522", "P6{{sub|5}}22"),
    180: ("P6222", "P6{{sub|2}}22"),
    181: ("P6422", "P6{{sub|4}}22"),
    182: ("P6322", "P6{{sub|3}}22"),

    183: ("P6mm", "P6mm"),
    184: ("P6cc", "P6cc"),
    185: ("P63cm", "P6{{sub|3}}cm"),
    186: ("P63mc", "P6{{sub|3}}mc"),

    187: ("P-6m2", "P{{overline|6}}m2"),
    188: ("P-6c2", "P{{overline|6}}c2"),
    189: ("P-62m", "P{{overline|6}}2m"),
    190: ("P-62c", "P{{overline|6}}2c"),

    191: ("P6/mmm", "P6/mmm"),
    192: ("P6/mcc", "P6/mcc"),
    193: ("P63/mcm", "P6{{sub|3}}/mcm"),
    194: ("P63/mmc", "P6{{sub|3}}/mmc"),

    195: ("P23", "P23"),
    196: ("F23", "F23"),
    197: ("I23", "I23"),
    198: ("P213", "P2{{sub|1}}3"),
    199: ("I213", "I2{{sub|1}}3"),

    200: ("Pm-3", "Pm{{overline|3}}"),
    201: ("Pn-3", "Pn{{overline|3}}"),
    202: ("Fm-3", "Fm{{overline|3}}"),
    203: ("Fd-3", "Fd{{overline|3}}"),
    204: ("Im-3", "Im{{overline|3}}"),
    205: ("Pa-3", "Pa{{overline|3}}"),
    206: ("Ia-3", "Ia{{overline|3}}"),

    207: ("P432", "P432"),
    208: ("P4232", "P4{{sub|2}}32"),
    209: ("F432", "F432"),
    210: ("F4132", "F4{{sub|1}}32"),
    211: ("I432", "I432"),
    212: ("P4332", "P4{{sub|3}}32"),
    213: ("P4132", "P4{{sub|1}}32"),
    214: ("I4132", "I4{{sub|1}}32"),

    215: ("P-43m", "P{{overline|4}}3m"),
    216: ("F-43m", "F{{overline|4}}3m"),
    217: ("I-43m", "I{{overline|4}}3m"),
    218: ("P-43n", "P{{overline|4}}3n"),
    219: ("F-43c", "F{{overline|4}}3c"),
    220: ("I-43d", "I{{overline|4}}3d"),

    221: ("Pm-3m", "Pm{{overline|3}}m"),
    222: ("Pn-3n", "Pn{{overline|3}}n"),
    223: ("Pm-3n", "Pm{{overline|3}}n"),
    224: ("Pn-3m", "Pn{{overline|3}}m"),
    225: ("Fm-3m", "Fm{{overline|3}}m"),
    226: ("Fm-3c", "Fm{{overline|3}}c"),
    227: ("Fd-3m", "Fd{{overline|3}}m"),
    228: ("Fd-3c", "Fd{{overline|3}}c"),
    229: ("Im-3m", "Im{{overline|3}}m"),
    230: ("Ia-3d", "Ia{{overline|3}}d"),
}

def template_raumgruppe(template, wikicode):
    """
    Converts German Wikipedia {{Raumgruppe|...}} templates
    into the corresponding formatted English Wikipedia text.

    The first parameter may contain either:
    - the German space-group number, e.g. 19
    - the German international short symbol, e.g. P212121

    Both forms produce the same English output.

    Example:

        {{Raumgruppe|19|lang}}
        {{Raumgruppe|P212121|lang}}

    both become:

        [[Space_group#Table_of_space_groups_in_3_dimensions|space group]]
        P2{{sub|1}}2{{sub|1}}2{{sub|1}} (NO. 19)
    """

    if not template.name.matches("Raumgruppe"):
        return

    if not template.has(1):
        logger.warning(
            f"Raumgruppe template without first parameter: {template}"
        )
        return

    value = str(template.get(1).value).strip()

    # Look up the space-group number.
    if value.isdigit():
        space_group_number = int(value)

        if space_group_number not in SPACE_GROUPS:
            logger.warning(
                f"Unknown Raumgruppe number: {value}"
            )
            return

    else:
        # Build reverse lookup from German symbol -> number.
        symbol_to_number = {
            german_symbol: number
            for number, (german_symbol, _) in SPACE_GROUPS.items()
        }

        space_group_number = symbol_to_number.get(value)

        if space_group_number is None:
            logger.warning(
                f"Unknown Raumgruppe symbol: {value}"
            )
            return

    # Retrieve the German and English symbols from the single
    # authoritative entry.
    german_symbol, english_symbol = SPACE_GROUPS[space_group_number]

    replacement = (
        "[[Space_group#Table_of_space_groups_in_3_dimensions|space group]] "
        f"{english_symbol} (NO. {space_group_number})"
    )

    wikicode.replace(template, replacement)

# -----------------------------------------
# Template Helper: Infobox Chemikalie
# -----------------------------------------
def template_infobox_chemikalie(template, wikicode):
    """Extracts data and removes the template from the wikicode."""
    if not template.name.matches("Infobox Chemikalie"):
        return None   

    data = {
            "Strukturformel": "",
            "CAS": "",
            "PubChem": "",
            "Summenformel": "",
            "Molare Masse": "",
            "Dichte": "",
        }

    # 1. Extract Strukturformel
    if template.has("Strukturformel"):
        val = template.get("Strukturformel").value
        links = val.filter_wikilinks()
        data["Strukturformel"] = str(links[0].title).split(':')[-1].strip() if links else str(val).strip()

    # 2. Extract CAS
    if template.has("CAS"):
        val = template.get("CAS").value
        nested = val.filter_templates()
        if nested and nested[0].name.matches("CASRN"):
            data["CAS"] = str(nested[0].get(1).value).strip()
        else:
            data["CAS"] = str(val).strip()

    # 3. Extract PubChem
    if template.has("PubChem"):
        data["PubChem"] = str(template.get("PubChem").value).strip()

    # 4. Extract Summenformel (Formula)
    if template.has("Summenformel"):
        data["Summenformel"] = str(template.get("Summenformel").value).strip()

    # 5. Extract Molare Masse (MolarMass)
    if template.has("Molare Masse"):
        val_mm = str(template.get("Molare Masse").value).strip()
        # Convert German decimal comma to decimal point (e.g. 337,42 -> 337.42)
        val_mm = re.sub(r'(\d+),(\d+)', r'\1.\2', val_mm)
        # Standardize German wikilink [[mol]] -> [[Mole (unit)|mol]]
        val_mm = val_mm.replace("[[mol]]", "[[Mole (unit)|mol]]")
        data["Molare Masse"] = val_mm

    # 6. Extract Dichte (Density)
    if template.has("Dichte"):
        val_density = str(template.get("Dichte").value).strip()
        # Convert German decimal comma to decimal point (e.g. 1,23 -> 1.23)
        val_density = re.sub(r'(\d+),(\d+)', r'\1.\2', val_density)
        data["Dichte"] = val_density

    # Remove the entire template from the parent wikicode object
    wikicode.remove(template)
    return data

# -----------------------------------------
# Tag Helper: Remove Substanzinfo Refs
# -----------------------------------------

# Template Substanzinfo needs to be removed, as there is no similar template in the English Wikipedia (translating DE -> EN)

def remove_template_substanzinfo_refs(wikicode):
    """
    Finds <ref> tags containing the Substanzinfo template.
    Removes them and any other refs sharing the same name.
    """
    names_to_remove = set()

    # Pass 1: Identify and remove primary references
    for tag in wikicode.filter_tags(matches="ref"):
        # Check if the reference contains the Substanzinfo template
        if any(t.name.matches("Substanzinfo") for t in tag.contents.filter_templates()):
            # Record the name if it has one
            if tag.has("name"):
                raw_name = str(tag.get("name").value).strip().strip('"')
                names_to_remove.add(raw_name)
            
            # Remove the tag from the wikicode
            try:
                wikicode.remove(tag)
            except ValueError:
                pass

    # Pass 2: Identify and remove "child" references (calls by name)
    if names_to_remove:
        for tag in wikicode.filter_tags(matches="ref"):
            if tag.has("name"):
                current_name = str(tag.get("name").value).strip().strip('"')
                if current_name in names_to_remove:
                    try:
                        wikicode.remove(tag)
                    except ValueError:
                        pass


# -----------------------------------------
# Template Helper: Google Buch
# -----------------------------------------

def convert_google_buch_to_url(template) -> str:
    """Converts {{Google Buch |BuchID=... |Seite=...}} to a URL string."""
    book_id = str(template.get("BuchID").value).strip() if template.has("BuchID") else ""
    page = str(template.get("Seite").value).strip() if template.has("Seite") else ""
    
    url = f"https://books.google.com/books?id={book_id}"
    if page:
        url += f"&pg=PA{page}"
    return url

def process_all_google_buch_placements(wikicode):
    """
    Scans every template in the document. If a template has a parameter 
    named 'url' or 'online', it converts any nested {{Google Buch}} into a string.
    """
    for template in wikicode.filter_templates():
        # Define the target parameters where unpacking is allowed
        target_params = ["url", "online", "Online", "URL"]
        
        for p_name in target_params:
            if template.has(p_name):
                param_value = template.get(p_name).value
                # Search for Google Buch inside this specific parameter
                for nested in param_value.filter_templates():
                    if nested.name.matches("Google Buch"):
                        url_string = convert_google_buch_to_url(nested)
                        param_value.replace(nested, url_string)

def check_for_orphaned_google_buch(wikicode):
    """
    Step 2: Check the entire document (inside and outside templates) 
    for any remaining {{Google Buch}} instances.
    """
    # mwparserfromhell's filter_templates finds all templates in the tree,
    # regardless of whether they are at the top level or nested.
    for template in wikicode.filter_templates():
        if template.name.matches("Google Buch"):
            logger.warning(
                f"--- WARNING: {{Google Buch}} found in unsupported context! ---\n"
                f"Location/Content: {template}\n"
                f"This template was NOT converted to a link."
            )

# -----------------------------------------
# 1. mwparserfromhell-based modifications
# -----------------------------------------
def use_mwparser(text: str):
    """
    Parses wikicode, applies template-specific modifications, 
    and returns the updated string and extracted data.
    """
    wikicode = mwparser.parse(text)
    extracted_data = {}  

    # Store all full references defined inside templates before we delete them
    ref_library = harvest_full_references(wikicode)

    # Handle Google Buch across ALL templates (nested in url/online)
    process_all_google_buch_placements(wikicode)
    check_for_orphaned_google_buch(wikicode)
    _convert_eu_legal_act_refs(wikicode)

# Iterate over remaining templates
    for template in list(wikicode.filter_templates()):
        name_lower = str(template.name).strip().lower()

        if name_lower == "eu-richtlinie":
                    template_eu_richtlinie(template)
        elif name_lower == "eu-verordnung":
            template_eu_verordnung(template)

        if name_lower == "eur-lex-rechtsakt":
            template_eur_lex_rechtsakt(template)

        elif name_lower == "casrn":
            template_casrn(template)

        elif name_lower == "webarchiv":
            template_webarchiv(template)

        elif name_lower == "gestis":
            template_gestis(template)

        elif name_lower == "römpponline":
            template_rompp_online(template)

        elif name_lower == "sigma-aldrich":
            template_sigma_aldrich(template)

        elif name_lower == "psm-verz":
            cite_web = render_psm_verz_as_cite_web(template)
            if cite_web is not None:
                wikicode.replace(template, cite_web)

        elif name_lower == "patent":
            template_patent(template)

        elif name_lower == "literatur":
            template_literatur(template)

        elif name_lower == "raumgruppe":
            template_raumgruppe(template, wikicode)

        elif name_lower == "infobox chemikalie":
            result = template_infobox_chemikalie(template, wikicode)
            if result:
                extracted_data["Infobox Chemikalie"] = result

        elif name_lower == "substanzinfo":
            remove_template_substanzinfo_refs(wikicode)

    # --- STEP C: RESTORE ORPHANS ---
    # If a full ref was only in the Infobox (or other deleted template),
    # move its content to the first available self-closing ref in the body.
    restore_orphaned_references(wikicode, ref_library)

    # Return the text as a string (the "Black Box" approach)
    modified_text = str(wikicode)
    return modified_text, extracted_data 

# -----------------------------------------
# 2. regex-based modifications
# -----------------------------------------
def regex_modifications(text: str, replacements: Iterable[Tuple[str, str]]) -> str:
    """Applies all regex replacements sequentially."""
    for pattern, replacement in replacements:
        text = re.sub(pattern, replacement, text)
    return text

# -----------------------------------------
# 3. Combined entrypoint
# -----------------------------------------
def rule_based_modifications(text: str, replacements: Iterable[Tuple[str, str]]):
    """
    Main pipeline: mwparser structure logic followed by regex cleanup.
    """
    # Structured parsing phase
    text, extracted_data = use_mwparser(text) 
    
    # Generic pattern cleanup phase
    text = regex_modifications(text, replacements)
    
    return text, extracted_data