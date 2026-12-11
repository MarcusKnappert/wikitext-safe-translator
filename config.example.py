# Copy this file to config.py and customize it for your local environment.

# --- PIPELINE CONFIGURATION ---
# Add one article title per line; blank lines are ignored.
GERMAN_ARTICLE = """
Chlorpyrifos-methyl
Chlorpyrifos
"""
TARGET_LANG = "EN-US"
PROMPT_PATH = "translation_prompt.txt"
CLEANUP_DAYS = 30

# --- INPUT & TRANSLATION CONFIGURATION ---
INPUT_MODE = "API"  # Options: "API" or "FILE"
INPUT_FILE_PATH = "temp_data/input_article.txt"
ENABLE_TRANSLATION = True  # Set to False to skip DeepL translation

# --- CATEGORY MAPPING CONFIGURATION ---
BLACKLIST_DE = [
    "Kategorie:Example German category",
]

BLACKLIST_EN = [
    "Category:Example English category",
]

# Replace with a descriptive identifier for your application.
# A contact address or project URL is useful if Wikipedia API requests need identification.
USER_AGENT = "WikiTranslation_Workflow/1.0"
