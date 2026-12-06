# b_placeholders_4.py

import re
import mwparserfromhell as mwparser


# Template:Chembox, with unique markers for replacement
CHEMBOX_TEMPLATE = """{{Chembox
<!-- Images -->
| ImageFile       = __IMAGE_PLACEHOLDER__
| ImageSize      = 
| ImageAlt       = 
<!-- Names -->
| IUPACName      = 
| OtherNames     = 
<!-- Sections -->
| Section1       = {{Chembox Identifiers
| CASNo          = __CAS_PLACEHOLDER__
| PubChem        = __PUBCHEM_PLACEHOLDER__
| SMILES         = 
  }}
| Section2       = {{Chembox Properties
| Formula        = __FORMULA_PLACEHOLDER__
| MolarMass      = __MOLARMASS_PLACEHOLDER__
| Appearance     = 
| Density        = __DENSITY_PLACEHOLDER__
| MeltingPt      = 
| BoilingPt      = 
| Solubility     = 
  }}
| Section3       = {{Chembox Hazards
| MainHazards    = 
| FlashPt        = 
| AutoignitionPt = 
  }}
}}"""


def insert_template_chembox_as_placeholder(text, count, placeholders, extracted_data):
    """
    Checks for 'Infobox Chemikalie' data and inserts a populated
    Chembox template as the first placeholder at the beginning of the text.
    """
    infobox = extracted_data.get("Infobox Chemikalie") if extracted_data else None
    
    # If no infobox data, do nothing and return original values
    if not infobox:
        return text, count, placeholders

    # Get values from infobox, default to empty string if key is missing or value is None
    val_image = infobox.get("Strukturformel") or ""
    val_cas = infobox.get("CAS") or ""
    val_pubchem = infobox.get("PubChem") or ""
    val_formula = infobox.get("Summenformel") or ""
    val_molar_mass = infobox.get("Molare Masse") or ""
    val_density = infobox.get("Dichte") or ""

    # Fill the template
    filled_chembox = CHEMBOX_TEMPLATE.replace("__CAS_PLACEHOLDER__", val_cas)
    filled_chembox = filled_chembox.replace("__PUBCHEM_PLACEHOLDER__", val_pubchem)
    filled_chembox = filled_chembox.replace("__IMAGE_PLACEHOLDER__", val_image)
    filled_chembox = filled_chembox.replace("__FORMULA_PLACEHOLDER__", val_formula)
    filled_chembox = filled_chembox.replace("__MOLARMASS_PLACEHOLDER__", val_molar_mass)
    filled_chembox = filled_chembox.replace("__DENSITY_PLACEHOLDER__", val_density)

    # Create and register the new placeholder
    count += 1
    placeholder = f"XXXX{count:05d}"
    placeholders[placeholder] = filled_chembox

    # Prepend the placeholder to the text
    modified_text = f"{placeholder}\n{text}"

    return modified_text, count, placeholders


def placeholders_via_regex(text, count, placeholders):
    # Combined and tightened patterns
    # 1. [[File: ... |
    # 2. <ref ... /> (Self-closing)
    # 3. <ref ... > ... </ref> (Paired tags)
    pattern = re.compile(r'''
        \[\[File:.*?\|                               # Match [[File:Text|
        | <ref\b[^>]*?/>                             # Match self-closing <ref ... />
        | <ref\b[^>]*?>[\s\S]*?</ref>                # Match full <ref ... >content</ref>
    ''', re.VERBOSE)

    def replace_pattern(match):
        nonlocal count
        count += 1
        placeholder = f"XXXX{count:05d}"
        placeholders[placeholder] = match.group()
        return placeholder

    modified_text = re.sub(pattern, replace_pattern, text)
    return modified_text, count, placeholders


def process_text_with_placeholders(text, extracted_data=None):
    """ Parent orchestrator for placeholder processing. """
    placeholders = {}
    count = 0  # shared counter

    # Step 1: Append Infobox Chemikalie data if present
    text, count, placeholders = insert_template_chembox_as_placeholder(
        text, count, placeholders, extracted_data
    )

    # Step 2: Regex-based placeholder processing
    text, count, placeholders = placeholders_via_regex(text, count, placeholders)

    return text, placeholders