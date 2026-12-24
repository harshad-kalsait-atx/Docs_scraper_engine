# FileForge

Keyword-driven file scraper. Search the web for PDFs, Office documents, CSV, web pages, notebooks, images and more
by keyword, filter the results down to real files, and download them — all through a local
**SearXNG** metasearch instance, so no API keys are needed.

> *FileForge* is a suggested name (it pairs with the included `query_forge.py`). Rename the repo freely.

## Project structure

```
.
├── scrape.py              # run this: python scrape.py "your keyword"
├── scrape.bat             # same without activating .venv: .\scrape "your keyword"
├── config.toml            # settings: number of results, file types, engines, ...
├── docs_scraper/          # the tool
│   ├── search.py          #   queries SearXNG, keeps only real file links
│   ├── downloader.py      #   downloads, validates by file signature, de-dupes, writes a manifest
│   ├── validate.py        #   checks downloaded bytes really match the file type
│   ├── query_loader.py    #   reads keyword lists from TXT/JSON/CSV files
│   ├── guard.py           #   blocks personal-ID harvesting queries
│   ├── settings.py        #   reads and checks config.toml
│   ├── config.py          #   the settings as used by the code, and the file types
│   ├── searxng.py         #   starts/stops the SearXNG Docker container
│   ├── runlog.py          #   one log file per run, plain-language error explanations
│   ├── cli.py             #   command-line interface (used by scrape.py)
│   ├── app.py             #   Streamlit web app
│   └── README.md
├── keyword_generation/
│   ├── query_forge.py     # builds many search-query variations to feed the scraper
│   └── README.md
├── searxng/
│   └── settings.yml       # SearXNG config (JSON output enabled)
├── requirements.txt
├── USAGE.md               # full step-by-step guide
└── .gitignore
```

## Quick start

1. **Start Docker Desktop.** The scraper starts and stops its search engine (SearXNG) in it.
2. **Set up the environment:**
   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
3. **Search:**
   ```powershell
   python scrape.py "machine learning lecture notes"      # all file types, downloaded
   python scrape.py keywords.txt                          # a list, one keyword per line
   # or the web app (start SearXNG yourself first, see USAGE.md):
   streamlit run docs_scraper/app.py
   ```

Full instructions (batch mode, all options, troubleshooting) are in **[USAGE.md](USAGE.md)**.

## Responsible use

This tool is for finding public documents and your own organisation's material. It **refuses
queries that look like attempts to harvest personal ID documents** (Aadhaar, PAN, SSN, …).
Do not use it to collect other people's personal data.

## Requirements

Python 3.11+ and Docker (for SearXNG).
