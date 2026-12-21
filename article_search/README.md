# Article search

`add_articles_to_db.py` collects German Wikipedia category articles, linked
English articles, and pageview totals into `wikipedia_articles.db`. The
collector uses Pywikibot; `export_wikipedia_analysis.py` turns that database into
`wikipedia_article_comparison.xlsx` using only the Python standard library.

## Setup

Use Python 3.10 or later. Create an isolated environment and install the
collector's dependency from the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r article_search/requirements.txt
```

Configure Pywikibot locally with a Wikimedia account. By default, the collector
looks for Pywikibot's `user-config.py` and configured password file in the
repository root. These files are local credentials and must not be committed;
the repository `.gitignore` excludes them. To use a different private config
directory, set `PYWIKIBOT_DIR` before starting the script.

The collector uses the configured English Wikipedia username for both wikis
and includes it in the request user-agent.

## Run

From the repository root:

```sh
.venv/bin/python article_search/add_articles_to_db.py
.venv/bin/python article_search/export_wikipedia_analysis.py
```

Set `CATEGORY_TITLE` and `CATEGORY_DEPTH` in `add_articles_to_db.py` before
running the collector. A depth of `0` (the default) includes only articles in
that category; `1` also includes articles in its direct subcategories, `2`
includes one more subcategory level, and so on.

The collector creates or updates `article_search/wikipedia_articles.db`. Run
the exporter after collection to create
`article_search/wikipedia_article_comparison.xlsx`. Both generated files are
ignored by Git.

## Ignore list

Before exporting, `export_wikipedia_analysis.py` reads `ignore_list.txt` from
this directory. Each non-empty line contains a German article title and a date
in `YYYY-MM-DD` format, separated by `|`; an optional third field can contain
notes. Whitespace around each field is ignored. Only titles with a listed date
less than three calendar years old are excluded from the workbook. Older
entries are kept. Missing or invalid dates are logged as warnings and do not
exclude the title. If the file is absent, the exporter logs an informational
message and exports without filtering.
