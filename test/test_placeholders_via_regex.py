"""
test_placeholders_via_regex.py

run only this file via (.venv) sandra@penguin:~/Linux_file_test/skript_wikipedia_uebersetzung$ python -m pytest test/test_placeholders_via_regex.py -v
"""

import pytest
from core.placeholders import placeholders_via_regex

CASES = [
    {
        "name": "1x_[[File:",
        "description": "Replace one [[File:...]]",
        "input": "Text [[File:Test.png|thumb]] end",
        "expected_text": "Text XXXX00001thumb]] end",
        "expected_count": 1,
        "expected_placeholders": {
            "XXXX00001": "[[File:Test.png|"
        }
    },
    {
        "name": "2x_<ref>",
        "description": "Replace two <ref>...</ref>",
        "input": "A<ref>one</ref>B<ref>two</ref>C",
        "expected_text": "AXXXX00001BXXXX00002C",
        "expected_count": 2,
        "expected_placeholders": {
            "XXXX00001": "<ref>one</ref>",
            "XXXX00002": "<ref>two</ref>"
        }
    },
        {
        "name": "multicalled_refs",
        "description": "Problem mit mehrmals benannten Refs",
        "input": """Industriell werden Perfluoralkyliodide meist mittels [[Fluortelomerisierung]] hergestellt.<ref name=":0">{{Literatur |Autor=Ravi  |Titel=Per- and Polyfluorinated Alkyl Substances: Occurrence and Toxicity  |Online=https://www.google.de/books/edition/Per_and_Polyfluorinated_Alkyl_Substances/FF5NEQAAQBAJ?hl=de&gbpv=1&dq=telomerization%20fluorotelomer%20alcohol&pg=PA17&printsec=frontcover |Abruf=2026-01-05}}</ref> Die komplette Synthese beginnt mit der Gewinnung von [[Fluorwasserstoff]] (HF) aus [[Calciumfluorid]].<ref name=":1" /> Dies ist ein Test.""",
        "expected_text": "Industriell werden Perfluoralkyliodide meist mittels [[Fluortelomerisierung]] hergestellt.XXXX00001 Die komplette Synthese beginnt mit der Gewinnung von [[Fluorwasserstoff]] (HF) aus [[Calciumfluorid]].XXXX00002 Dies ist ein Test.",
        "expected_count": 2,
        "expected_placeholders": {
            "XXXX00001": """<ref name=\":0\">{{Literatur |Autor=Ravi  |Titel=Per- and Polyfluorinated Alkyl Substances: Occurrence and Toxicity  |Online=https://www.google.de/books/edition/Per_and_Polyfluorinated_Alkyl_Substances/FF5NEQAAQBAJ?hl=de&gbpv=1&dq=telomerization%20fluorotelomer%20alcohol&pg=PA17&printsec=frontcover |Abruf=2026-01-05}}</ref>""",
            "XXXX00002": """<ref name=\":1\" />"""
        }
    }
    

]

@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_placeholders_via_regex(case):
    placeholders = {}
    text, count, ph = placeholders_via_regex(case["input"], 0, placeholders)
    assert text == case["expected_text"]
    assert count == case["expected_count"]
    assert ph == case["expected_placeholders"]
