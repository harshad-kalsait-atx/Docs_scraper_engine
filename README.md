# FileForge

Keyword-driven file scraper. Search the web for PDFs, images, Office documents, and more
by keyword, filter the results down to real files, and download them — all through a local
**SearXNG** metasearch instance, so no API keys are needed.

> *FileForge* is a suggested name (it pairs with the included `query_forge.py`). Rename the repo freely.

## Project structure

```
.
├── docs_scraper/          # the tool
│   ├── search.py          #   queries SearXNG, keeps only real file links
│   ├── downloader.py      #   downloads, validates by file signature, de-dupes, writes a manifest
│   ├── validate.py        #   checks downloaded bytes really match the file type
│   ├── query_loader.py    #   reads query_forge's JSON/CSV for batch mode
│   ├── guard.py           #   blocks personal-ID harvesting queries
│   ├── config.py          #   settings (engine URL, file types, limits)
│   ├── cli.py             #   command-line interface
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

1. **Start SearXNG** (needs Docker):
   ```powershell
   docker run --rm -d --name searxng -p 8080:8080 -v "${PWD}\searxng:/etc/searxng" searxng/searxng
   ```
2. **Set up the environment:**
   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
3. **Search:**
   ```powershell
   python -m docs_scraper.cli "machine learning lecture notes" --types pdf,image --max 10 --download
   # or the web app:
   streamlit run docs_scraper/app.py
   ```

Full instructions (batch mode, all options, troubleshooting) are in **[USAGE.md](USAGE.md)**.

## Responsible use

This tool is for finding public documents and your own organisation's material. It **refuses
queries that look like attempts to harvest personal ID documents** (Aadhaar, PAN, SSN, …).
Do not use it to collect other people's personal data.

## Requirements

Python 3.10+ and Docker (for SearXNG).
