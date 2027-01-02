"""
test_rule_based_modifications.py

Run via: 
python -m pytest tests/test_rule_based_modifications.py -v

More verbose: 
python -m pytest tests/test_rule_based_modifications.py -vv -l
"""

from unittest.mock import Mock, patch

import pytest
import requests
# Adjust the import path based on your actual file name
from core.rule_based_modifications import rule_based_modifications

CASES = [
    {
        "name": "literatur_date_conversion",
        "description": "Convert YYYY-MM to Month YYYY in Literatur template",
        "input": "Source: <ref>{{Literatur |Autor=Test |Datum=2012-06 |Titel=Paper}}</ref>",
        "replacements": [],
        "expected_text": "Source: <ref>{{Literatur |Autor=Test |Datum=June 2012 |Titel=Paper}}</ref>",
        "expected_data": {}
    },
    {
        "name": "literatur_no_change",
        "description": "Do not touch dates that are already in correct format or just a year",
        "input": "{{Literatur |Datum=January 2020}} and {{Literatur |Datum=2020}}",
        "replacements": [],
        "expected_text": "{{Literatur |Datum=January 2020}} and {{Literatur |Datum=2020}}",
        "expected_data": {}
    },
    {
        "name": "patent_full_conversion_reactive_blue",
        "description": "Vollständige Übersetzung des Patent-Templates basierend auf Reactive Blue 19 Beispiel",
        "input": "Reactive Blue 19 ist einer der ältesten, bereits 1949 patentierten<ref>{{Patent | Land =DE| V-Nr = 965902| Typ = | Titel = Verfahren zum Fixieren | A-Datum =1949-07-19 | V-Datum =1957-09-19 | Erfinder =Johannes Heyna | Anmelder = Hoechst AG}}</ref>",
        "replacements": [],
        "expected_text": "Reactive Blue 19 ist einer der ältesten, bereits 1949 patentierten<ref>{{Cite patent|country=DE|number= 965902| Typ = |title= Verfahren zum Fixieren |fdate=1949-07-19 |pubdate=1957-09-19 |invent1=Johannes Heyna |assign= Hoechst AG}}</ref>",
        "expected_data": {}
    },
    {
        "name": "patent_robustness_check",
        "description": "Prüft Robustheit gegen Zeilenumbrüche, unnötige Parameter (code/db) und Kleinschreibung",
        "input": "{{Patent\n| land = US\n| v-nr = 12345\n| code = ABC\n| db = PatentDB\n}}",
        "replacements": [],
        "expected_text": "{{Cite patent|country= US\n|number= 12345\n}}",
        "expected_data": {}
    },
    {
        "name": "infobox_extraction_and_removal",
        "description": "Extract data from Infobox Chemikalie and remove the template from text",
        "input": "Header\n{{Infobox Chemikalie |Strukturformel=[[Datei:Example.svg]] |CAS={{CASRN|64-17-5}} |PubChem=702}}\nBody text",
        "replacements": [],
        "expected_text": "Header\n\nBody text",
        "expected_data": {
            "Infobox Chemikalie": {
                "Strukturformel": "Example.svg",
                "CAS": "64-17-5",
                "PubChem": "702",
                "Summenformel": "",
                "Molare Masse": "",
                "Dichte": ""
            }
        }
    },
    {
        "name": "substanzinfo_simple_removal",
        "description": "Remove Substanzinfo inside a ref tag with no name",
        "input": "Text.<ref>{{Substanzinfo|Name=Test|CAS=123}}</ref> End.",
        "replacements": [],
        "expected_text": "Text. End.",
        "expected_data": {}
    },
    {
        "name": "substanzinfo_named_orphan_removal",
        "description": "Remove primary Substanzinfo ref and its named child reference",
        "input": "Start.<ref name=\":0\">{{Substanzinfo|Name=Test}}</ref> Mid.<ref name=\":0\" /> End.",
        "replacements": [],
        "expected_text": "Start. Mid. End.",
        "expected_data": {}
    },
    {
        "name": "substanzinfo_group_removal",
        "description": "Remove Substanzinfo ref even when a group is defined",
        "input": "Start.<ref group=\"S\" name=\":1\">{{Substanzinfo|Name=Test}}</ref> End.",
        "replacements": [],
        "expected_text": "Start. End.",
        "expected_data": {}
    },
    {
        "name": "combined_mwparser_and_regex",
        "description": "Apply both template logic and subsequent regex cleanup",
        "input": "{{Literatur |Datum=2020-01}} result: old_value",
        "replacements": [("old_value", "new_value")],
        "expected_text": "{{Literatur |Datum=January 2020}} result: new_value",
        "expected_data": {}
    },
    {
        "name": "casrn_to_cas_conversion",
        "description": "Convert {{CASRN|...|Q...}} to {{CAS|...}} and strip Wikidata Q-IDs",
        "input": (
            "test text {{CASRN|4197-07-3|Q18620079}}\n"
            "{{CASRN|548-80-1|Q27269278}}\n"
            "{{CASRN|4197-09-5|Q81987292}}\n"
            "{{CASRN|5850-63-5|Q111184068}}"
        ),
        "replacements": [],
        "expected_text": (
            "test text {{CAS|4197-07-3}}\n"
            "{{CAS|548-80-1}}\n"
            "{{CAS|4197-09-5}}\n"
            "{{CAS|5850-63-5}}"
        ),
        "expected_data": {}
    },
    {
        "name": "sigma_aldrich_german_parameters_to_english",
        "description": "Convert the German Sigma-Aldrich reference to English parameters",
        "input": (
            '<ref name="Sigma" >{{Sigma-Aldrich|SIAL|45349|'
            "Name=Bitertanol, PESTANAL|Abruf=2017-05-19}}</ref>"
        ),
        "replacements": [],
        "expected_text": (
            '<ref name="Sigma" >{{Sigma-Aldrich|SIAL|id=45349|'
            "name=Bitertanol, PESTANAL|access-date=2017-05-19}}</ref>"
        ),
        "expected_data": {}
    },
    {
        "name": "rompp_online_abruf_to_datum",
        "description": "Rename RömppOnline's Abruf parameter to Datum",
        "input": "{{RömppOnline|Titel=Article|Abruf=2025-03-14|Quelle=Römpp}}",
        "replacements": [],
        "expected_text": "{{RömppOnline|Titel=Article|Datum=2025-03-14|Quelle=Römpp}}",
        "expected_data": {}
    },
    {
        "name": "rompp_online_existing_datum_wins",
        "description": "Keep an existing RömppOnline Datum and remove Abruf",
        "input": "{{RömppOnline|Abruf=2025-03-14|Datum=2024-01-02|Titel=Article}}",
        "replacements": [],
        "expected_text": "{{RömppOnline|Datum=2024-01-02|Titel=Article}}",
        "expected_data": {}
    },
    {
        "name": "rompp_online_case_insensitive_parameter_names",
        "description": "Match RömppOnline and Abruf parameter names case-insensitively",
        "input": "{{römpponline|abruf=2025-03-14}}",
        "replacements": [],
        "expected_text": "{{römpponline|Datum=2025-03-14}}",
        "expected_data": {}
    },
    {
        "name": "sigma_aldrich_english_parameters_unchanged",
        "description": "Keep the already translated Sigma-Aldrich reference unchanged",
        "input": (
            '<ref name="Sigma" >{{Sigma-Aldrich|SIAL|id=45349|'
            "name=Bitertanol, PESTANAL|access-date=2017-05-19}}</ref>"
        ),
        "replacements": [],
        "expected_text": (
            '<ref name="Sigma" >{{Sigma-Aldrich|SIAL|id=45349|'
            "name=Bitertanol, PESTANAL|access-date=2017-05-19}}</ref>"
        ),
        "expected_data": {}
    },
    {
        "name": "sigma_aldrich_accessdate_alias_to_access_date",
        "description": "Normalize the English template's accessdate alias",
        "input": (
            '<ref name="Sigma" >{{Sigma-Aldrich|SIAL|id=45349|'
            "name=Bitertanol, PESTANAL|accessdate=2017-05-19}}</ref>"
        ),
        "replacements": [],
        "expected_text": (
            '<ref name="Sigma" >{{Sigma-Aldrich|SIAL|id=45349|'
            "name=Bitertanol, PESTANAL|access-date=2017-05-19}}</ref>"
        ),
        "expected_data": {}
    },
    {
        "name": "psm_verz_metconazol_to_cite_web",
        "description": "Resolve the Metconazol EU pesticide ID and convert its reference. Checked by MK; looks good and parses correctly.",
        "input": '<ref name="PSM">{{PSM-Verz|EU=Metconazole |CH=Metconazole |A=Metconazol |D=Metconazol |Abruf=2016-03-13}}</ref>',
        "replacements": [],
        "expected_text": '<ref name="PSM">{{Cite web |title=EU Pesticides Database Active substance: Metconazole |url=https://ec.europa.eu/food/plant/pesticides/eu-pesticides-database/start/screen/active-substances/details/211 |access-date=2016-03-13 |website=ec.europa.eu}}</ref>',
        "expected_data": {}
    },
    {
        "name": "psm_verz_db_link",
        "description": "Resolve EU=DB to the EU pesticides database landing page. Checked by MK; looks good and parses correctly.",
        "input": "{{PSM-Verz|EU=DB}}",
        "replacements": [],
        "expected_text": "{{Cite web |title=EU Pesticides Database |url=https://ec.europa.eu/food/plant/pesticides/eu-pesticides-database/start/screen/active-substances |website=ec.europa.eu}}",
        "expected_data": {}
    },
    {
        "name": "psm_verz_numeric_id",
        "description": "Use a supplied EU substance ID directly in the link and title",
        "input": "{{PSM-Verz|EU=211}}",
        "replacements": [],
        "expected_text": "{{Cite web |title=EU Pesticides Database Active substance ID: 211 |url=https://ec.europa.eu/food/plant/pesticides/eu-pesticides-database/start/screen/active-substances/details/211 |website=ec.europa.eu}}",
        "expected_data": {}
    },
    {
        "name": "psm_verz_chloridazon_alias.",
        "description": "Resolve the Chloridazon alias from the local EU mapping. Checked by MK; looks good and parses correctly.",
        "input": "<ref>{{PSM-Verz|EU=Chloridazon (aka pyrazone)|Abruf=2023-04-06}}</ref>",
        "replacements": [],
        "expected_text": "<ref>{{Cite web |title=EU Pesticides Database Active substance: Chloridazon (aka pyrazone) |url=https://ec.europa.eu/food/plant/pesticides/eu-pesticides-database/start/screen/active-substances/details/538 |access-date=2023-04-06 |website=ec.europa.eu}}</ref>",
        "expected_data": {}
    },
    {
        "name": "webarchiv_chloridazon_ref",
        "description": "Convert a Webarchiv Wayback reference from German Wikipedia article Chloridazon. Checked by MK; looks good and parses correctly.",
        "input": "Es wirkt durch Hemmung der [[Photosynthese]] und der [[Hill-Reaktion]] und wird über die Wurzeln der Pflanzen aufgenommen.<ref>{{Webarchiv|text=Einsatzhinweise für Herbizide im Rübenanbau |url=http://www.zuckerruebe.ch/pdf/sonderausgabe.PDF |wayback=20070928031713}} (PDF; 190&nbsp;kB).</ref>",
        "replacements": [],
        "expected_text": "Es wirkt durch Hemmung der [[Photosynthese]] und der [[Hill-Reaktion]] und wird über die Wurzeln der Pflanzen aufgenommen.<ref>{{Webarchive|url=https://web.archive.org/web/20070928031713/http://www.zuckerruebe.ch/pdf/sonderausgabe.PDF|date=2007-09-28|title=Einsatzhinweise für Herbizide im Rübenanbau}} (PDF; 190&nbsp;kB).</ref>",
        "expected_data": {}
    },
    {
        "name": "webarchiv_mittelalter_list_entry",
        "description": "Convert a bibliography-list Webarchiv from German Wikipedia article Mittelalter. Checked by MK; looks good and parses correctly.",
        "input": "* Ingrid Heidrich: {{Webarchiv |url=http://www-igh.histsem.uni-bonn.de/wwwmahinweis.asp |wayback=20111223053734 |text=''Einführung in die Geschichte des Mittelalters''}} (überarbeitete elektronische Fassung von ''Einführung in die Geschichte des europäischen Mittelalters'', H-C-I, Bad Münstereifel 2003, ISBN 3-00-010998-6)",
        "replacements": [],
        "expected_text": "* Ingrid Heidrich: {{Webarchive|url=https://web.archive.org/web/20111223053734/http://www-igh.histsem.uni-bonn.de/wwwmahinweis.asp|date=2011-12-23|title=''Einführung in die Geschichte des Mittelalters''}} (überarbeitete elektronische Fassung von ''Einführung in die Geschichte des europäischen Mittelalters'', H-C-I, Bad Münstereifel 2003, ISBN 3-00-010998-6)",
        "expected_data": {}
    },
    {
        "name": "webarchiv_gemeinfreiheit_bot_metadata",
        "description": "Drop German-only bot metadata when converting a reference from German article Gemeinfreiheit. Checked by MK; looks good and parses correctly.",
        "input": "<ref>Universität Bayreuth: {{Webarchiv|url=http://www.gkrw.uni-bayreuth.de/index.php?id=95 |wayback=20131210061246 |text=DFG-Graduiertenkolleg »Geistiges Eigentum und Gemeinfreiheit« |archiv-bot=2025-03-23 08:23:28 InternetArchiveBot }}</ref>",
        "replacements": [],
        "expected_text": "<ref>Universität Bayreuth: {{Webarchive|url=https://web.archive.org/web/20131210061246/http://www.gkrw.uni-bayreuth.de/index.php?id=95|date=2013-12-10|title=DFG-Graduiertenkolleg »Geistiges Eigentum und Gemeinfreiheit«}}</ref>",
        "expected_data": {}
    },
    {
        "name": "webarchiv_webcite_id",
        "description": "Convert a WebCite ID and safely include the original URL",
        "input": "{{Webarchiv|url=http://example.org/a?x=1&b=2|webciteID=A7C2b3X4y|text=Archived page}}",
        "replacements": [],
        "expected_text": "{{Webarchive|url=https://www.webcitation.org/A7C2b3X4y?url=http://example.org/a%3Fx%3D1%26b%3D2|title=Archived page}}",
        "expected_data": {}
    },
    {
        "name": "webarchiv_archive_today",
        "description": "Convert the archive-today snapshot ID and derive its date",
        "input": "{{Webarchiv|url=https://example.org/page|archive-today=20170605040302|text=Archived page}}",
        "replacements": [],
        "expected_text": "{{Webarchive|url=https://archive.today/20170605040302/https://example.org/page|date=2017-06-05|title=Archived page}}",
        "expected_data": {}
    },
    {
        "name": "webarchiv_archive_is_alias",
        "description": "Accept archive-is as the archive-today alias",
        "input": "{{Webarchiv|url=https://example.org/page|archive-is=2017.06.05-123456}}",
        "replacements": [],
        "expected_text": "{{Webarchive|url=https://archive.today/2017.06.05-123456/https://example.org/page|date=2017-06-05}}",
        "expected_data": {}
    },
    {
        "name": "webarchiv_generic_archive_url",
        "description": "Map a generic archive URL and archive date",
        "input": "{{Webarchiv|url=https://example.org/page|archiv-url=https://archive.example/snapshot/123|archiv-datum=2017-06-05|text=Archived page}}",
        "replacements": [],
        "expected_text": "{{Webarchive|url=https://archive.example/snapshot/123|date=2017-06-05|title=Archived page}}",
        "expected_data": {}
    },
    {
        "name": "webarchiv_simplifies_german_only_options",
        "description": "Omit German-only rendering and maintenance parameters",
        "input": "{{Webarchiv|url=https://example.org/page|wayback=20170605040302|text=Archived page|format=PDF; 234 kB|()=[]|original=1|archiv-bot=Bot}}",
        "replacements": [],
        "expected_text": "{{Webarchive|url=https://web.archive.org/web/20170605040302/https://example.org/page|date=2017-06-05|title=Archived page}}",
        "expected_data": {}
    },
]

@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_rule_based_modifications(case):
    # Execute the function
    # Note: we pass case["replacements"] which is a list of (pattern, repl) tuples
    actual_text, actual_data = rule_based_modifications(case["input"], case["replacements"])
    
    # Verify the text was transformed correctly
    assert actual_text == case["expected_text"], f"Failed text match for: {case['name']}"
    
    # Verify the extracted dictionary matches
    # We use a simple comparison for the dict. 
    # If a case doesn't define expected_data, we assume it should be empty.
    expected_data = case.get("expected_data", {})
    assert actual_data == expected_data, f"Failed data extraction for: {case['name']}"


def test_raumgruppe_conversion():
    """
    Test Raumgruppe conversion using both accepted German inputs:
    - space-group number
    - international short symbol

    Each pair must produce exactly the same English output.
    """

    test_cases = [
        (
            "19",
            "P212121",
            "[[Space_group#Table_of_space_groups_in_3_dimensions|space group]] "
            "P2{{sub|1}}2{{sub|1}}2{{sub|1}} (NO. 19)",
        ),
        (
            "15",
            "C2/c",
            "[[Space_group#Table_of_space_groups_in_3_dimensions|space group]] "
            "C2/c (NO. 15)",
        ),
        (
            "227",
            "Fd-3m",
            "[[Space_group#Table_of_space_groups_in_3_dimensions|space group]] "
            "Fd{{overline|3}}m (NO. 227)",
        ),
    ]

    for number, symbol, expected in test_cases:
        # Test input using the German space-group number
        input_number = f"{{{{Raumgruppe|{number}|lang}}}}"
        actual_number, data_number = rule_based_modifications(
            input_number, []
        )

        assert actual_number == expected, (
            f"Failed number conversion for Raumgruppe {number}: "
            f"expected {expected!r}, got {actual_number!r}"
        )
        assert data_number == {}

        # Test input using the German international short symbol
        input_symbol = f"{{{{Raumgruppe|{symbol}|lang}}}}"
        actual_symbol, data_symbol = rule_based_modifications(
            input_symbol, []
        )

        assert actual_symbol == expected, (
            f"Failed symbol conversion for Raumgruppe {symbol}: "
            f"expected {expected!r}, got {actual_symbol!r}"
        )
        assert data_symbol == {}

        # Most importantly: both German inputs must produce
        # exactly the same English output.
        assert actual_number == actual_symbol


@patch("core.rule_based_modifications.requests.get")
def test_eu_richtlinie_uses_english_eli_title(get):
    response = Mock()
    response.text = (
        '<div class="eli-main-title">Commission Directive 2006/74/EC of '
        '21 August 2006 amending Council Directive 91/414/EEC</div>'
    )
    get.return_value = response

    actual_text, actual_data = rule_based_modifications(
        "{{EU-Richtlinie|2006|74|titel=der Kommission vom 21. August 2006}}",
        [],
    )

    assert actual_text == (
        "{{Citation|title=Commission Directive 2006/74/EC of 21 August 2006 "
        "amending Council Directive 91/414/EEC|"
        "url=http://data.europa.eu/eli/dir/2006/74|language=en}}"
    )
    assert actual_data == {}
    get.assert_called_once_with(
        "http://data.europa.eu/eli/dir/2006/74",
        headers={"User-Agent": "WikitextSafeTranslator/1.0"},
        timeout=15,
    )


@patch("core.rule_based_modifications.requests.get")
def test_eur_lex_rechtsakt_uses_english_official_title(get):
    response = Mock()
    response.text = (
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:cdm="http://publications.europa.eu/ontology/cdm#">'
        "<cdm:expression_title>Commission Directive 2009/82/EC "
        "concerning tetraconazole</cdm:expression_title></rdf:RDF>"
    )
    get.return_value = response

    actual_text, actual_data = rule_based_modifications(
        "{{EUR-Lex-Rechtsakt|reihe=L|jahr=2009|amtsblattnummer=196|"
        "anfangsseite=10|titel=zur Änderung der Richtlinie 91/414/EWG}}",
        [],
    )

    assert actual_text == (
        "{{Citation|title=Commission Directive 2009/82/EC concerning "
        "tetraconazole|url=https://eur-lex.europa.eu/legal-content/EN/ALL/"
        "?uri=uriserv:OJ.L_.2009.196.01.0010.01.ENG|date=2009|language=en}}"
    )
    assert actual_data == {}
    get.assert_called_once_with(
        "https://publications.europa.eu/resource/oj/"
        "JOL_2009_196_R_0010_01.ENG",
        headers={"User-Agent": "WikitextSafeTranslator/1.0"},
        timeout=15,
    )


@patch("core.rule_based_modifications.requests.get")
def test_eur_lex_rechtsakt_removes_redundant_german_reference_lead_in(get):
    response = Mock()
    response.text = (
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:cdm="http://publications.europa.eu/ontology/cdm#">'
        "<cdm:expression_title>Commission Directive 2009/82/EC</cdm:expression_title>"
        "</rdf:RDF>"
    )
    get.return_value = response
    article = (
        "<ref>Richtlinie 2009/82/EG des Rates vom 13. Juli 2009 "
        "{{EUR-Lex-Rechtsakt|reihe=L|jahr=2009|amtsblattnummer=196|"
        "anfangsseite=10|titel=Deutscher Titel}}</ref>"
    )

    actual_text, _ = rule_based_modifications(article, [])

    assert actual_text == (
        "<ref>{{Citation|title=Commission Directive 2009/82/EC|"
        "url=https://eur-lex.europa.eu/legal-content/EN/ALL/"
        "?uri=uriserv:OJ.L_.2009.196.01.0010.01.ENG|date=2009|language=en}}</ref>"
    )


@patch("core.rule_based_modifications.requests.get")
def test_eu_verordnung_ref_is_replaced_with_citation(get):
    response = Mock()
    response.text = (
        '<meta name="DC.title" content="Commission Implementing Regulation '
        "(EU) No 540/2011\">"
    )
    get.return_value = response
    article = (
        '<ref name="EU">Die Europäische Kommission: '
        "{{EU-Verordnung|2011|540|typ=Durchführungsverordnung|"
        "titel=der Kommission vom 25. Mai 2011}}.</ref>"
    )

    actual_text, _ = rule_based_modifications(article, [])

    assert actual_text == (
        '<ref name="EU">{{Citation|title=Commission Implementing Regulation '
        "(EU) No 540/2011|url=http://data.europa.eu/eli/"
        "reg_impl/2011/540/oj|language=en}}.</ref>"
    )
    get.assert_called_once_with(
        "http://data.europa.eu/eli/reg_impl/2011/540/oj",
        headers={"User-Agent": "WikitextSafeTranslator/1.0"},
        timeout=15,
    )


@patch("core.rule_based_modifications.requests.get")
def test_eur_lex_rechtsakt_uses_cellar_expression_title_not_celex_id(get):
    response = Mock()
    response.text = (
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:cdm="http://publications.europa.eu/ontology/cdm#">'
        "<cdm:title>32002R2076</cdm:title>"
        "<cdm:expression_title>Commission Regulation (EC) "
        "No 2076/2002 of 20 November 2002 extending the time period "
        "referred to in Article 8(2) of Council Directive 91/414/EEC and "
        "concerning the non-inclusion of certain active substances in Annex I "
        "to that Directive and the withdrawal of authorisations for plant "
        "protection products containing these substances (Text with EEA "
        "relevance)</cdm:expression_title></rdf:RDF>"
    )
    get.return_value = response
    title = (
        "Commission Regulation (EC) No 2076/2002 of 20 November 2002 "
        "extending the time period referred to in Article 8(2) of Council "
        "Directive 91/414/EEC and concerning the non-inclusion of certain "
        "active substances in Annex I to that Directive and the withdrawal "
        "of authorisations for plant protection products containing these "
        "substances (Text with EEA relevance)"
    )

    actual_text, _ = rule_based_modifications(
        "{{EUR-Lex-Rechtsakt|reihe=L|jahr=2002|amtsblattnummer=319|"
        "anfangsseite=3|titel=Deutscher Titel}}",
        [],
    )

    assert f"title={title}" in actual_text
    assert "32002R2076" not in actual_text
    assert actual_text.startswith("{{Citation|")
    get.assert_called_once_with(
        "https://publications.europa.eu/resource/oj/"
        "JOL_2002_319_R_0003_01.ENG",
        headers={"User-Agent": "WikitextSafeTranslator/1.0"},
        timeout=15,
    )


@patch(
    "core.rule_based_modifications.requests.get",
    side_effect=requests.ConnectionError("CELLAR unavailable"),
)
def test_eur_lex_rechtsakt_keeps_source_title_when_lookup_fails(get):
    actual_text, actual_data = rule_based_modifications(
        "<ref>Richtlinie 2009/82/EG des Rates vom 13. Juli 2009 "
        "{{EUR-Lex-Rechtsakt|reihe=L|jahr=2009|amtsblattnummer=196|"
        "anfangsseite=10|titel=Deutscher Titel}}</ref>",
        [],
    )

    assert actual_text == (
        "<ref>Richtlinie 2009/82/EG des Rates vom 13. Juli 2009 "
        "{{Citation|title=Deutscher Titel|"
        "url=https://eur-lex.europa.eu/legal-content/EN/ALL/"
        "?uri=uriserv:OJ.L_.2009.196.01.0010.01.ENG|date=2009|language=en}}</ref>"
    )
    assert actual_data == {}
    get.assert_called_once_with(
        "https://publications.europa.eu/resource/oj/"
        "JOL_2009_196_R_0010_01.ENG",
        headers={"User-Agent": "WikitextSafeTranslator/1.0"},
        timeout=15,
    )


@pytest.mark.parametrize(
    ("typ", "eli_type"),
    [
        ("Verordnung", "reg"),
        ("Durchführungsverordnung", "reg_impl"),
        ("Delegierte Verordnung", "reg_del"),
    ],
)
@patch("core.rule_based_modifications.requests.get")
def test_eu_verordnung_uses_type_specific_eli_url(get, typ, eli_type):
    response = Mock()
    response.text = "<meta name='DC.title' content='English regulation title'>"
    get.return_value = response

    actual_text, actual_data = rule_based_modifications(
        f"{{{{EU-Verordnung|2011|540|typ={typ}|titel=German title}}}}",
        [],
    )

    assert actual_text == (
        "{{Citation|title=English regulation title|"
        f"url=http://data.europa.eu/eli/{eli_type}/2011/540/oj|language=en}}}}"
    )
    assert actual_data == {}


@pytest.mark.parametrize(
    "response_text",
    [
        "<div class='eli-main-title'>Four</div>",
        "<html><body>No document title</body></html>",
    ],
    ids=["short-title", "missing-title"],
)
@patch("core.rule_based_modifications.requests.get")
def test_eu_template_falls_back_to_german_title_when_page_title_is_unusable(
    get, response_text
):
    response = Mock()
    response.text = response_text
    metadata_response = Mock()
    metadata_response.text = "<rdf:RDF />"
    get.side_effect = [response, metadata_response]

    actual_text, _ = rule_based_modifications(
        "{{EU-Richtlinie|2006|74|titel=German fallback title}}",
        [],
    )

    assert actual_text == (
        "{{Citation|title=German fallback title|"
        "url=http://data.europa.eu/eli/dir/2006/74|language=en}}"
    )


@patch("core.rule_based_modifications.requests.get")
def test_eu_template_uses_cellar_title_when_eli_page_has_no_response(get):
    metadata_response = Mock()
    metadata_response.text = (
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:cdm="http://publications.europa.eu/ontology/cdm#">'
        "<cdm:expression_title>Commission Directive 2006/74/EC title"
        "</cdm:expression_title></rdf:RDF>"
    )
    get.side_effect = [
        requests.ConnectionError("ELI page unavailable"),
        metadata_response,
    ]

    actual_text, _ = rule_based_modifications(
        "{{EU-Richtlinie|2006|74|titel=German fallback title}}",
        [],
    )

    assert actual_text == (
        "{{Citation|title=Commission Directive 2006/74/EC title|"
        "url=http://data.europa.eu/eli/dir/2006/74|language=en}}"
    )
    assert get.call_args_list[1].args == (
        "https://publications.europa.eu/resource/celex/32006L0074.ENG",
    )


@patch("core.rule_based_modifications.requests.get")
def test_eu_template_accepts_page_title_with_exactly_five_characters(get):
    response = Mock()
    response.text = "<h1>Title</h1>"
    get.return_value = response

    actual_text, _ = rule_based_modifications(
        "{{EU-Richtlinie|2006|74|titel=German fallback title}}",
        [],
    )

    assert actual_text == (
        "{{Citation|title=Title|"
        "url=http://data.europa.eu/eli/dir/2006/74|language=en}}"
    )


@patch(
    "core.rule_based_modifications.requests.get",
    side_effect=requests.ConnectionError("EU-Lex unavailable"),
)
def test_eu_template_falls_back_when_page_request_fails(get):
    actual_text, _ = rule_based_modifications(
        "{{EU-Verordnung|2011|540|typ=Durchführungsverordnung|"
        "titel=German fallback title}}",
        [],
    )

    assert actual_text == (
        "{{Citation|title=German fallback title|"
        "url=http://data.europa.eu/eli/reg_impl/2011/540/oj|language=en}}"
    )
    assert get.call_count == 2