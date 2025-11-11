# b_placeholders_4.py

import re
import mwparserfromhell as mwparser


def placeholders_via_regex(text, count, placeholders):
    """
    Handles regex-based placeholder replacements.
    Can be easily extended with new regex patterns.
    """
    pattern = re.compile(r'''
        \[\[File:.*?\|                            # Match [[File:Some text|
        | <ref\s+name\s*=\s*".*?"\s*/>            # Match <ref name="REFNAME"/> 
        | <ref\s+name\s*=\s*".*?"\s*>.*?</ref>    # Match <ref name="REFNAME">Reference text</ref>
        | <ref>.*?</ref>                          # Match <ref>Reference text</ref>
    ''', re.VERBOSE)

    def replace_pattern(match):
        nonlocal count
        count += 1
        placeholder = f"XXXX{count:05d}"
        placeholders[placeholder] = match.group()
        return placeholder

    modified_text = re.sub(pattern, replace_pattern, text)
    return modified_text, count, placeholders


def process_text_with_placeholders(text):
    """
    Parent orchestrator that coordinates all placeholder creation steps.
    Keeps track of the placeholder dictionary and shared counter.
    """
    placeholders = {}
    count = 0  # shared placeholder counter across all strategies

    # Step 1 – Insert Chembox filled with previously extracted values as placeholder

    # Step 2 – regex-based placeholders (e.g. <ref> and [[File:...]])
    text, count, placeholders = placeholders_via_regex(text, count, placeholders)

    return text, placeholders