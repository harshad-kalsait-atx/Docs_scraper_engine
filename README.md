# DocScout

Give it a keyword, and it finds and downloads matching files from the web: PDFs, Office documents,
CSV, notebooks, images and more. Searches go through a local **SearXNG** metasearch engine, so no
API keys are needed.

- **Several search engines:** the next one is asked when the first has too few links.
- **Real files only:** every download is checked, so login and error pages are thrown away.
- **Nothing gets lost:** `links.xlsx` lists every link ever found and whether it was downloaded.
- **Dashboard:** choose file types, engines and counts, and manage links and files, without editing anything.
- **Clear logs:** each run has its own log, with failures explained in plain words.

## Quick start

You need Python 3.11+ and Docker Desktop, which must be running.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

streamlit run docs_scraper/app.py                   # the dashboard, opens in your browser

python scrape.py "machine learning lecture notes"   # or the command line: one keyword
python scrape.py keywords.txt                       # a list, one keyword per line
```

The defaults are in [config.toml](config.toml). **Save as my defaults** in the dashboard changes them too.

## What you get

| Where | What |
|---|---|
| `downloads\<keyword>\<type>\` | the files |
| `downloads\links.xlsx` | every link with its query, engine and status: one sheet per run, plus **All links** |
| `downloads\manifest.csv` | every download attempt, with the reason for each failure |
| `downloads\results.csv` | what the last run found |
| `logs\` | one detailed log per run |

## Project structure

```
.
├── scrape.py            # start here: python scrape.py "your keyword"
├── scrape.bat           # the same without activating .venv: .\scrape "your keyword"
├── config.toml          # all settings
├── .streamlit/          # colours of the dashboard
├── requirements.txt
├── docs/
│   ├── USAGE.md         # full guide and troubleshooting
│   └── ARCHITECTURE.md  # diagrams and how the code fits together
├── docs_scraper/        # the code
│   ├── cli.py           #   command line
│   ├── app.py           #   dashboard (Streamlit)
│   ├── app_pages/       #   its pages: search, overview, links, files, logs
│   ├── assets/          #   its logo
│   ├── ui.py            #   its look and shared helpers
│   ├── scraper.py       #   one whole run: search, download, record
│   ├── core/            #   settings, file types, data models, errors, logging
│   ├── search/          #   keyword files, query guard, SearXNG, search strategies
│   ├── download/        #   downloading and checking files
│   └── storage/         #   links.xlsx, manifest and results
└── searxng/             # SearXNG configuration
```

## Documentation

- [Usage guide](docs/USAGE.md): all options, the dashboard, troubleshooting
- [Architecture](docs/ARCHITECTURE.md): diagrams, classes and where to change what

## Responsible use

This tool is for finding public documents and your own organisation's material. It refuses queries
that combine personal ID terms (Aadhaar, PAN, SSN, …) with number fragments. Do not use it to
collect other people's personal data.
