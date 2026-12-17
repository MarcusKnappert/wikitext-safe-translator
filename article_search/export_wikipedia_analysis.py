#!/usr/bin/env python3
"""Export article lengths and pageviews from wikipedia_articles.db to an Excel workbook.

The database is expected to be in the same directory as this script, as created by
collect_wikipedia_category.py. Only Python's standard library is required.
"""

from __future__ import annotations

from pathlib import Path
from datetime import date, datetime, timezone
import logging
import sqlite3
import zipfile
from xml.etree import ElementTree as ET


SCRIPT_DIR = Path(__file__).resolve().parent
DATABASE_FILE = SCRIPT_DIR / "wikipedia_articles.db"
IGNORE_LIST_FILE = SCRIPT_DIR / "ignore_list.txt"
OUTPUT_FILE = SCRIPT_DIR / "wikipedia_article_comparison.xlsx"

# Open XML namespaces used by .xlsx files.
MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
DOC_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
CORE_NS = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
DC_NS = "http://purl.org/dc/elements/1.1/"
DCTERMS_NS = "http://purl.org/dc/terms/"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
APP_NS = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
VT_NS = "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"
XML_NS = "http://www.w3.org/XML/1998/namespace"

ET.register_namespace("", MAIN_NS)
ET.register_namespace("r", DOC_REL_NS)
ET.register_namespace("pr", PKG_REL_NS)
ET.register_namespace("ct", CONTENT_NS)
ET.register_namespace("cp", CORE_NS)
ET.register_namespace("dc", DC_NS)
ET.register_namespace("dcterms", DCTERMS_NS)
ET.register_namespace("xsi", XSI_NS)
ET.register_namespace("ep", APP_NS)
ET.register_namespace("vt", VT_NS)

HEADERS = [
    "German article",
    "English article",
    "English characters",
    "German characters",
    "Character ratio (EN / DE)",
    "English pageviews (30 days)",
    "German pageviews (30 days)",
    "Pageview ratio (EN / DE)",
    "English unavailable days",
    "German unavailable days",
    "English pageview period (UTC)",
    "German pageview period (UTC)",
]

# Widths are in Excel's approximate character units.
COLUMN_WIDTHS = [38, 38, 19, 19, 23, 23, 23, 22, 22, 22, 28, 28]


def qname(namespace: str, local_name: str) -> str:
    return f"{{{namespace}}}{local_name}"


def ratio(numerator: int | None, denominator: int | None) -> float | None:
    """Return numerator / denominator, leaving the cell blank when undefined."""
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def pageview_period(start: str | None, end: str | None) -> str | None:
    if not start or not end:
        return None
    return f"{start} to {end}"


def read_ignore_list(today: date | None = None) -> set[str]:
    if not IGNORE_LIST_FILE.exists():
        logging.info(
            "Ignore list not found at %s; exporting all articles.",
            IGNORE_LIST_FILE,
        )
        return set()

    current_date = today or date.today()
    cutoff_year = current_date.year - 3
    try:
        cutoff_date = current_date.replace(year=cutoff_year)
    except ValueError:
        # A leap-day export date has no exact calendar-day equivalent three years earlier.
        cutoff_date = current_date.replace(year=cutoff_year, day=28)

    ignored_titles: set[str] = set()
    for line_number, line in enumerate(
        IGNORE_LIST_FILE.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        if not line.strip():
            continue

        fields = [field.strip() for field in line.split("|", maxsplit=2)]
        if len(fields) < 2 or not fields[0] or not fields[1]:
            logging.warning(
                "Ignoring malformed ignore-list entry on line %d: %s",
                line_number,
                line,
            )
            continue

        try:
            listed_date = date.fromisoformat(fields[1])
            if listed_date.isoformat() != fields[1]:
                raise ValueError("date must use YYYY-MM-DD format")
        except ValueError:
            logging.warning(
                "Ignoring invalid date on ignore-list line %d: %s",
                line_number,
                fields[1],
            )
            continue

        if listed_date > cutoff_date:
            ignored_titles.add(fields[0])

    return ignored_titles


def read_rows(today: date | None = None) -> list[list[object]]:
    if not DATABASE_FILE.exists():
        raise FileNotFoundError(
            f"Database not found: {DATABASE_FILE}\n"
            "Place this script beside wikipedia_articles.db, then run it again."
        )

    ignored_titles = read_ignore_list(today)

    with sqlite3.connect(DATABASE_FILE) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT
                german_title,
                english_title,
                german_text,
                english_text,
                german_pageviews_30d,
                german_pageviews_unavailable_days,
                german_pageviews_start_date,
                german_pageviews_end_date,
                english_pageviews_30d,
                english_pageviews_unavailable_days,
                english_pageviews_start_date,
                english_pageviews_end_date
            FROM articles
            ORDER BY german_title COLLATE NOCASE
            """
        ).fetchall()

    result: list[list[object]] = []
    for row in rows:
        german_title = row["german_title"] or ""
        if german_title in ignored_titles:
            continue

        german_text = row["german_text"]
        english_text = row["english_text"]
        german_chars = len(german_text) if german_text is not None else None
        english_chars = len(english_text) if english_text is not None else None

        german_views = row["german_pageviews_30d"]
        english_views = row["english_pageviews_30d"]

        result.append([
            german_title,
            row["english_title"] or "",
            english_chars,
            german_chars,
            ratio(english_chars, german_chars),
            english_views,
            german_views,
            ratio(english_views, german_views),
            row["english_pageviews_unavailable_days"],
            row["german_pageviews_unavailable_days"],
            pageview_period(
                row["english_pageviews_start_date"],
                row["english_pageviews_end_date"],
            ),
            pageview_period(
                row["german_pageviews_start_date"],
                row["german_pageviews_end_date"],
            ),
        ])

    return result


def column_name(number: int) -> str:
    """Convert a 1-based column number to an Excel column label."""
    letters = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def add_inline_string(cell: ET.Element, value: object) -> None:
    cell.set("t", "inlineStr")
    inline = ET.SubElement(cell, qname(MAIN_NS, "is"))
    text_element = ET.SubElement(inline, qname(MAIN_NS, "t"))
    text = str(value)
    if text[:1].isspace() or text[-1:].isspace():
        text_element.set(qname(XML_NS, "space"), "preserve")
    text_element.text = text


def build_sheet_xml(data_rows: list[list[object]]) -> bytes:
    all_rows: list[list[object]] = [HEADERS, *data_rows]
    if not data_rows:
        # Excel tables conventionally include at least one body row. Keep it blank.
        all_rows.append([None] * len(HEADERS))
    last_row = len(all_rows)
    last_col = column_name(len(HEADERS))

    root = ET.Element(qname(MAIN_NS, "worksheet"))
    ET.SubElement(root, qname(MAIN_NS, "dimension"), {"ref": f"A1:{last_col}{last_row}"})

    views = ET.SubElement(root, qname(MAIN_NS, "sheetViews"))
    view = ET.SubElement(views, qname(MAIN_NS, "sheetView"), {"workbookViewId": "0"})
    ET.SubElement(view, qname(MAIN_NS, "pane"), {
        "ySplit": "1", "topLeftCell": "A2", "activePane": "bottomLeft", "state": "frozen"
    })
    ET.SubElement(view, qname(MAIN_NS, "selection"), {
        "pane": "bottomLeft", "activeCell": "A2", "sqref": "A2"
    })

    ET.SubElement(root, qname(MAIN_NS, "sheetFormatPr"), {"defaultRowHeight": "18"})
    cols = ET.SubElement(root, qname(MAIN_NS, "cols"))
    for index, width in enumerate(COLUMN_WIDTHS, start=1):
        ET.SubElement(cols, qname(MAIN_NS, "col"), {
            "min": str(index), "max": str(index), "width": str(width), "customWidth": "1"
        })

    sheet_data = ET.SubElement(root, qname(MAIN_NS, "sheetData"))
    numeric_columns = {3, 4, 6, 7, 9, 10}
    ratio_columns = {5, 8}

    for row_number, values in enumerate(all_rows, start=1):
        row_element = ET.SubElement(sheet_data, qname(MAIN_NS, "row"), {"r": str(row_number)})
        for column_number, value in enumerate(values, start=1):
            cell_ref = f"{column_name(column_number)}{row_number}"
            cell = ET.SubElement(row_element, qname(MAIN_NS, "c"), {"r": cell_ref})
            if row_number == 1:
                cell.set("s", "1")  # Header style.
                add_inline_string(cell, value)
            elif value is None:
                # Keep missing values genuinely blank rather than converting them to zero.
                continue
            elif column_number in numeric_columns or column_number in ratio_columns:
                cell.set("s", "3" if column_number in ratio_columns else "2")
                cell.set("t", "n")
                ET.SubElement(cell, qname(MAIN_NS, "v")).text = str(value)
            else:
                add_inline_string(cell, value)

    ET.SubElement(root, qname(MAIN_NS, "pageMargins"), {
        "left": "0.7", "right": "0.7", "top": "0.75", "bottom": "0.75",
        "header": "0.3", "footer": "0.3"
    })
    # A real Excel table adds built-in table styling and table-level filters.
    table_parts = ET.SubElement(root, qname(MAIN_NS, "tableParts"), {"count": "1"})
    ET.SubElement(table_parts, qname(MAIN_NS, "tablePart"), {qname(DOC_REL_NS, "id"): "rId1"})
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def build_table_xml(data_rows: list[list[object]]) -> bytes:
    last_row = max(2, len(data_rows) + 1)
    last_col = column_name(len(HEADERS))
    root = ET.Element(qname(MAIN_NS, "table"), {
        "id": "1",
        "name": "ArticleComparison",
        "displayName": "ArticleComparison",
        "ref": f"A1:{last_col}{last_row}",
        "totalsRowShown": "0",
    })
    ET.SubElement(root, qname(MAIN_NS, "autoFilter"), {"ref": f"A1:{last_col}{last_row}"})
    columns = ET.SubElement(root, qname(MAIN_NS, "tableColumns"), {
        "count": str(len(HEADERS))
    })
    for index, header in enumerate(HEADERS, start=1):
        ET.SubElement(columns, qname(MAIN_NS, "tableColumn"), {
            "id": str(index), "name": header
        })
    ET.SubElement(root, qname(MAIN_NS, "tableStyleInfo"), {
        "name": "TableStyleMedium2",
        "showFirstColumn": "0",
        "showLastColumn": "0",
        "showRowStripes": "1",
        "showColumnStripes": "0",
    })
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def styles_xml() -> bytes:
    # Two simple custom number formats: integer counts and three-decimal ratios.
    xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="{MAIN_NS}">
  <numFmts count="2">
    <numFmt numFmtId="164" formatCode="#,##0"/>
    <numFmt numFmtId="165" formatCode="0.000"/>
  </numFmts>
  <fonts count="2">
    <font><sz val="11"/><color theme="1"/><name val="Calibri"/><family val="2"/></font>
    <font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="Calibri"/><family val="2"/></font>
  </fonts>
  <fills count="3">
    <fill><patternFill patternType="none"/></fill>
    <fill><patternFill patternType="gray125"/></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FF1F4E78"/><bgColor indexed="64"/></patternFill></fill>
  </fills>
  <borders count="2">
    <border><left/><right/><top/><bottom/><diagonal/></border>
    <border><left/><right/><top/><bottom style="thin"><color rgb="FFD9E2F3"/></bottom><diagonal/></border>
  </borders>
  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
  <cellXfs count="4">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
    <xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>
    <xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
    <xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
  </cellXfs>
  <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>'''
    return xml.encode("utf-8")


def write_workbook(data_rows: list[list[object]]) -> None:
    last_row = max(2, len(data_rows) + 1)
    last_col = column_name(len(HEADERS))

    content_types = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<ct:Types xmlns:ct="{CONTENT_NS}">
  <ct:Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <ct:Default Extension="xml" ContentType="application/xml"/>
  <ct:Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <ct:Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <ct:Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
  <ct:Override PartName="/xl/tables/table1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.table+xml"/>
  <ct:Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
  <ct:Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>
</ct:Types>'''

    package_rels = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<pr:Relationships xmlns:pr="{PKG_REL_NS}">
  <pr:Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
  <pr:Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
  <pr:Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>
</pr:Relationships>'''

    workbook_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="{MAIN_NS}" xmlns:r="{DOC_REL_NS}">
  <bookViews><workbookView xWindow="0" yWindow="0" windowWidth="24000" windowHeight="12000" activeTab="0"/></bookViews>
  <sheets><sheet name="Articles" sheetId="1" r:id="rId1"/></sheets>
  <calcPr calcId="191029"/>
</workbook>'''

    workbook_rels = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<pr:Relationships xmlns:pr="{PKG_REL_NS}">
  <pr:Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <pr:Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</pr:Relationships>'''

    sheet_rels = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<pr:Relationships xmlns:pr="{PKG_REL_NS}">
  <pr:Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/table" Target="../tables/table1.xml"/>
</pr:Relationships>'''

    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    core_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="{CORE_NS}" xmlns:dc="{DC_NS}" xmlns:dcterms="{DCTERMS_NS}" xmlns:xsi="{XSI_NS}">
  <dc:creator>Wikipedia article analysis</dc:creator>
  <cp:lastModifiedBy>Wikipedia article analysis</cp:lastModifiedBy>
  <dcterms:created xsi:type="dcterms:W3CDTF">{timestamp}</dcterms:created>
  <dcterms:modified xsi:type="dcterms:W3CDTF">{timestamp}</dcterms:modified>
</cp:coreProperties>'''

    app_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<ep:Properties xmlns:ep="{APP_NS}" xmlns:vt="{VT_NS}">
  <ep:Application>Wikipedia article analysis exporter</ep:Application>
</ep:Properties>'''

    with zipfile.ZipFile(OUTPUT_FILE, "w", compression=zipfile.ZIP_DEFLATED) as workbook:
        workbook.writestr("[Content_Types].xml", content_types)
        workbook.writestr("_rels/.rels", package_rels)
        workbook.writestr("docProps/core.xml", core_xml)
        workbook.writestr("docProps/app.xml", app_xml)
        workbook.writestr("xl/workbook.xml", workbook_xml)
        workbook.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        workbook.writestr("xl/styles.xml", styles_xml())
        workbook.writestr("xl/worksheets/sheet1.xml", build_sheet_xml(data_rows))
        workbook.writestr("xl/worksheets/_rels/sheet1.xml.rels", sheet_rels)
        workbook.writestr("xl/tables/table1.xml", build_table_xml(data_rows))


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    rows = read_rows()
    if not rows:
        print("Warning: the database contains no article rows; exporting a headers-only table.")
    write_workbook(rows)
    print(f"Exported {len(rows):,} article row(s) to: {OUTPUT_FILE}")
    print("Character counts include wikitext markup and whitespace.")
    print("Ratios are English / German; undefined ratios are left blank.")
    print("Pageview unavailable-day counts and collection periods are included for context.")


if __name__ == "__main__":
    main()
