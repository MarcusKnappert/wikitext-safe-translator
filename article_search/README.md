# Article search

`testPYBOTv2.py` collects German Wikipedia category articles, linked English
articles, and pageview totals into `wikipedia_articles.db`. The collector uses
Pywikibot; `export_wikipedia_analysis.py` turns that database into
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
.venv/bin/python article_search/testPYBOTv2.py
.venv/bin/python article_search/export_wikipedia_analysis.py
```

The collector creates or updates `article_search/wikipedia_articles.db`. Run
the exporter after collection to create
`article_search/wikipedia_article_comparison.xlsx`. Both generated files are
ignored by Git.
