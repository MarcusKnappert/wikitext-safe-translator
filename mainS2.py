import os
import json
import logging
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Set up logging
logging.basicConfig(level=logging.INFO)

# Set the directory path and file names
#input_directory = r"C:\Users\user\Documents\Marcus at S\Skript Wikipedia Übersetzung"
#placeholders_file_path = os.path.join(input_directory, "placeholders.json")
#edited_translated_file_path = os.path.join(input_directory, "output 1 translation with placeholders.txt")
#final_output_file_path = os.path.join(input_directory, "output 2 translation with references.txt")

# Set the directory path and file names
# Use the script's current directory as the base path, ignoring the CWD set by VS Code.
input_directory = os.path.dirname(os.path.abspath(__file__))

# These files will now be correctly located next to the script (main1.py)
placeholders_file_path = os.path.join(input_directory, "placeholders.json")
edited_translated_file_path = os.path.join(input_directory, "output 1 translation with placeholders.txt")
final_output_file_path = os.path.join(input_directory, "output 2 translation with references.txt")

# The rest of your script follows...

# Read placeholders and their corresponding original texts from the JSON file
try:
    with open(placeholders_file_path, "r", encoding="utf-8") as placeholders_file:
        placeholders_dict = json.load(placeholders_file)
except FileNotFoundError:
    logging.error(f"Placeholders file not found: {placeholders_file_path}")
    exit(1)

# Read the manually edited translated text from a TXT file
try:
    with open(edited_translated_file_path, "r", encoding="utf-8") as edited_translated_file:
        edited_translated_text = edited_translated_file.read()
except FileNotFoundError:
    logging.error(f"Edited translated file not found: {edited_translated_file_path}")
    exit(1)

# Replace placeholders with original texts
final_text = edited_translated_text
for placeholder, original_text in placeholders_dict.items():
    final_text = final_text.replace(placeholder, original_text)

# Save the final text with the original references reintroduced to a TXT file
with open(final_output_file_path, "w", encoding="utf-8") as final_output_file:
    final_output_file.write(final_text)
logging.info(f"Final translated text with original references saved to '{final_output_file_path}'")
