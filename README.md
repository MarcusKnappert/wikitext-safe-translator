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
3. `mainS3_publish.py` publishes the finalized article with Pywikibot. It never
   overwrites an existing English page; if the target page already exists, it
   still attempts to add it as a sitelink to the German article's existing
   Wikidata item. After a successful publication or link, it adds the German
   title to `article_search/ignore_list.txt`. The configured English Wikipedia
   username is reused for Wikidata login. Existing ignore-list entries and
   sitelinks are left unchanged; a Wikidata edit failure is logged.
   Pywikibot keeps MediaWiki's recommended `maxlag=5` safeguard enabled; if
   persistent replica lag exhausts retries, the script reports that separately
   from login or permission errors and should be rerun when the API is healthy.
   See the [MediaWiki maxlag documentation](https://www.mediawiki.org/wiki/Manual:Maxlag_parameter).

Configure article titles, language, input mode, and prompt in `config.py`
(create it from `config.example.py`). Set `DEEPL_AUTH_KEY` in `.env`. Run the
stages separately. The Pywikibot account used by the publisher must also be
allowed to create English Wikipedia pages and edit Wikidata:

```bash
python mainS1_translate.py
python mainS2_finalize.py
python mainS3_publish.py
```

## Templates

Template-specific conversions run during deterministic preprocessing, before
placeholder protection and translation.

### RömppOnline

German `{{RömppOnline}}` templates keep their name and other parameters;
`Abruf=` is renamed to `Datum=`. If `Datum=` is already present, its value is
preserved and `Abruf=` is removed.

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

### PSM-Verz

German `{{PSM-Verz}}` templates with an `EU=` value are converted to an English
`{{Cite web}}` reference for the EU Pesticides Database. For substance names,
the title includes `Active substance: <EU value>`. The substance ID is looked
up in the local snapshot at `data/psm_verz_eu_mapping.json`; `EU=DB` links to
the database landing page, and a numeric `EU=` value is used directly as an
ID and included in the title. The `Abruf=` value becomes `access-date=`.

Refresh the snapshot from the EU mapping subpage maintained on German Wikipedia
with:

```bash
python3 scripts/update_psm_verz_eu_mapping.py
```

Only the EU database entry is emitted; the German template's national registry
parameters (`CH=`, `A=`, and `D=`) are not represented in this citation.

### EU legal acts

German `{{EU-Richtlinie}}` and `{{EU-Verordnung}}` templates are converted to
English `{{Citation}}` references with ELI links. `{{EUR-Lex-Rechtsakt}}` is
converted to an English `{{Citation}}` with a URL to EUR-Lex. All three forms
retrieve the English title from official metadata. References containing one
of these legal-act templates are reduced to the resolved citation (preserving
terminal punctuation), which removes surrounding text such as German agency
prefixes. If title lookup fails, the original surrounding text remains. The
`EUR-Lex-Rechtsakt` form uses the English Official Journal expression from the
Publications Office CELLAR service; the ELI forms fall back to CELLAR metadata
if the EUR-Lex page has no usable title. They retain the template's `titel` if
no usable English title can be retrieved.
Regulation ELI paths vary by type: `Verordnung` uses `reg`,
`Durchführungsverordnung` uses `reg_impl`, and `Delegierte Verordnung` uses
`reg_del`.
