# Wikitext Safe Translator

This project translates German Wikipedia wikitext into English while preserving
markup and references.

## Pipeline

1. `mainS1_translate.py` fetches an article (or reads a configured file), applies
   deterministic template and text rules, protects markup with placeholders,
   and translates the remaining text with DeepL. Intermediate files are written
   to `temp_data/`.
2. `mainS2_finalize.py` restores protected content, saves the final wikitext,
   and creates an HTML preview. It does not publish the article.
3. `mainS3_publish.py` publishes the finalized article with Pywikibot. It stops
   if an English interwiki target or page already exists.

Configure article titles, language, input mode, and prompt in `config.py`
(create it from `config.example.py`). Set `DEEPL_AUTH_KEY` in `.env`. Run the
stages separately:

```bash
python mainS1_translate.py
python mainS2_finalize.py
python mainS3_publish.py
```

## Templates

Template-specific conversions run during deterministic preprocessing, before
placeholder protection and translation.

### Webarchiv

German `{{Webarchiv}}` is converted to the English `{{Webarchive}}` format.
The German `url` is the original page URL; the English `url` must be the
archived URL. The converter builds that URL for Wayback, WebCite, and
archive.today/archive.is, or uses `archiv-url` for other archives. It maps
snapshot IDs or `archiv-datum` to `date` when available, and `text` to
`title`.

German-only display and maintenance parameters (`format`, `()`, `original`,
and `archiv-bot`) are omitted because they have no direct equivalent in the
English template.
