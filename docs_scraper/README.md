# docs_scraper

The core tool. It searches the web by keyword and finds and downloads files, using a local
SearXNG metasearch instance (no API keys). See the top-level [USAGE.md](../USAGE.md) for the
full guide.

## How it works
1. **search.py** searches every keyword and file type in parallel threads. It asks the engines
   listed in `config.toml` in order, moving on only while results are short, keeps direct file
   links and removes duplicate URLs. Requests to one engine are spaced out, and an engine that
   blocks us is rested for a few minutes. A query that already contains `filetype:` is used as-is.
2. **downloader.py** downloads in parallel (at most 2 at a time per website, 25 MB cap) and
   retries temporary failures. It checks that the content is the right kind of file, removes
   exact duplicates by SHA-256, and writes `manifest.json`/`manifest.csv`.
3. **runlog.py** writes one detailed log file per run and explains errors in plain words.
4. **guard.py** refuses queries that try to harvest personal ID documents (Aadhaar, PAN, …).
5. **query_loader.py** reads keyword lists from TXT, JSON and CSV files.

## Setup
`scrape.py` starts SearXNG in Docker when needed; the web app needs it running already.
Its address is `url` in `config.toml` (the env var `SEARXNG_URL` overrides it).
From the project root:
```
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Command line
From the project root: `python scrape.py --help`

## Web app
```
streamlit run docs_scraper/app.py
```
