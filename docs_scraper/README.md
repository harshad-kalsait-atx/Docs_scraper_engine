# docs_scraper

The core tool. It searches the web by keyword and finds or downloads PDFs, images, Word,
PowerPoint, Excel, TXT/CSV and ZIP files, using a local SearXNG metasearch instance (no API
keys). See the top-level [USAGE.md](../USAGE.md) for the full guide.

## How it works
1. **search.py** sends `"<keyword> filetype:<ext>"` to SearXNG for each document extension,
   and uses SearXNG's `images` category for pictures. It keeps only direct file links and
   removes duplicate URLs. A query that already contains `filetype:` is used as-is.
2. **downloader.py** fetches each file with a 25 MB cap. It checks the file's magic bytes
   (`%PDF-`, PNG/JPEG headers, `PK` for docx/pptx/xlsx/zip), removes exact duplicates by
   SHA-256, and writes `manifest.json`/`manifest.csv`.
3. **guard.py** refuses queries that try to harvest personal ID documents (Aadhaar, PAN, …).
4. **query_loader.py** reads query files produced by `../keyword_generation/query_forge.py`
   for batch mode.

## Setup
SearXNG must be running on http://localhost:8080 (override with env var `SEARXNG_URL`).
From the project root:
```
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Command line
```
python -m docs_scraper.cli "machine learning lecture notes" --types pdf,image,ppt --max 10 --download
python -m docs_scraper.cli "climate change report" --types all --max 5
python -m docs_scraper.cli --queries-file test_queries.json --types pdf,ppt --download
```
Types: `pdf, image, word, ppt, excel, text, archive` or `all`.
Output goes to `downloads/<keyword>/<type>/`.

## Web app
```
streamlit run docs_scraper/app.py
```
