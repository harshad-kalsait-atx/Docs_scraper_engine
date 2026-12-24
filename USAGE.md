# How to use the whole system

This project finds and downloads files (PDF, images, Office docs, etc.) from the web by
keyword. It has three parts that work in a chain:

```
  keyword_generation/query_forge.py      docs_scraper/ (search + download)        SearXNG
  builds many search-query strings  ───►  runs queries, filters, downloads  ───►  the search
       (optional step)                    files, writes a manifest                engine (:8080)
```

You don't have to use all three. The simplest use is just **docs_scraper + SearXNG**.
query_forge is only for when you want to search *many* keyword variations at once.

All commands below are run from the project root, with the virtual environment active
(`.venv\Scripts\Activate.ps1`). Where a command is written as `python ...`, that means the
project's `.venv` Python.

---

## 0. One-time setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Needs Python 3.11+ and Docker (for SearXNG).

---

## 1. SearXNG (the search engine)

`python scrape.py ...` starts SearXNG in Docker by itself, and stops it again after the search.
You only need **Docker Desktop running**. If SearXNG was already running, it is used and left
running. Turn this off with `auto_start` / `auto_stop` in `config.toml`; with `auto_stop = false`
the container `docs-scraper-searxng` keeps running until you `docker stop docs-scraper-searxng`.

Don't run two scrapes at the same time with `auto_stop` on: the first to finish its search may
stop SearXNG for the other.

**The web app does not start SearXNG.** Start it first, and stop it later with `docker stop searxng`:

```powershell
docker run --rm -d --name searxng -p 8080:8080 -v "${PWD}\searxng:/etc/searxng" searxng/searxng
```

---

## 2. Use it — three ways

### A) Web app (easiest, best for a demo)

```powershell
streamlit run docs_scraper/app.py
```

1. Keep mode on **"Single keyword"**.
2. Type a keyword, e.g. `machine learning lecture notes`.
3. Pick file types (all are selected at first).
4. Set results per type, click **Search**.
5. Results show in a tab per type (images as thumbnails). Tick rows and
   **Download selected**, or **Download all**, then grab the **ZIP** of saved files.

### B) Command line (one command does everything)

```powershell
python scrape.py "machine learning lecture notes"
```

This searches **all** file types, downloads what it finds and writes a log. Without activating
the virtual environment, `.\scrape "machine learning lecture notes"` does the same.

Give several keywords (quote each one), or a file with a list of them:

```powershell
python scrape.py "neural networks" "data mining"
python scrape.py keywords.txt
python scrape.py keywords.json
```

`keywords.txt` has one keyword per line (blank lines and lines starting with `#` are ignored):

```
# my topics
deep learning lecture notes
climate change data
```

`keywords.json` is a list, or an object with a `keywords` list:

```json
["deep learning lecture notes", "climate change data"]
```

**Settings:** the defaults (number of results, file types, engines, workers, folders, size limit,
Docker) are in **`config.toml`**, with a comment for each. Options on the command line win over it:

| Option | Meaning |
|---|---|
| `--types pdf,csv,excel` | only these: `pdf, word, excel, csv, ppt, html, text, json, xml, notebook, ebook, archive, image` (default: all) |
| `--max 20` | max results per keyword **and** type (default 10) |
| `--list-only` | list the links without downloading |
| `--engines "yandex,google cse"` | search engines for documents, tried in this order |
| `--list-engines` | show all engine names you can use |
| `--workers 12` | parallel downloads (default 8) |
| `--max-keywords 100` | how many keywords of a list to run (default 50) |
| `--out DIR` / `--logs DIR` | where files and logs go (default `downloads\` and `logs\`) |

Files land in `downloads\<keyword>\<type>\`, with `results.json`/`results.csv` (what the last
run found) and `manifest.json`/`manifest.csv` (every download, with size, checksum and, for
failures, an explanation).

**Which engine found what:** shown on screen for every search and file, summed up at the end, and
kept in the `engine` column of `results.csv` and `manifest.csv`.

**Logs:** each run writes `logs\run_<date>_<time>.log` with the settings used, every
search request, the engine behind each link, ignored links, Docker start/stop, download, retry and error. To see only the failures:
`Select-String "ERROR|WARNING" logs\run_*.log`

### C) Many keyword variations with query_forge

```powershell
python keyword_generation\query_forge.py -k "neural network" "deep learning" -f pdf pptx --json test_queries.json --quiet
python scrape.py test_queries.json --max 5
```

See `keyword_generation\README.md` for its options (synonyms, sites with `-s`, exclusions, etc.).
A query with its own `filetype:` is only searched for that type.

In the web app: switch to **"Keyword file"** and upload the TXT, JSON or CSV file.

> **Keep batches small.** Searches run in parallel, but each search engine still gets at most one
> request every 1.5 seconds (`delay_seconds` in `config.toml`), because going faster gets you
> blocked. All 13 file types take roughly 20-40 seconds of searching per keyword; pick fewer
> `--types` to speed up a long list.

---

## 3. What the tool protects against

- **Personal-ID guard:** queries that look like attempts to harvest identity documents
  (Aadhaar, PAN, SSN, etc. with number fragments) are refused — single and batch mode alike.
- **File validation:** every download's content is checked, so HTML error
  pages and mislabelled files are rejected.
- **De-duplication:** identical files (same SHA-256) are saved only once.
- **Size cap:** files above 25 MB are skipped.

---

## 4. Full test run (verify the whole setup)

With Docker Desktop running and the venv active:

```powershell
# 1. single keyword, list only (fast sanity check)
python scrape.py "machine learning lecture notes" --types pdf --max 5 --list-only

# 2. single keyword with download
python scrape.py "data structures notes" --types pdf,ppt --max 3

# 3. guard works (should say the keyword was refused)
python scrape.py "aadhar 1234"

# 4. batch mode
python keyword_generation\query_forge.py -k "neural network" "deep learning" -f pdf --json test_queries.json --quiet
python scrape.py test_queries.json --types pdf --max 3

# 5. web app (opens in browser; needs SearXNG started by hand, section 1)
streamlit run docs_scraper/app.py
```

Clean up test artifacts afterwards: `del test_queries.json` and `Remove-Item downloads -Recurse`.

---

## 5. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| "Docker is not running" | Start Docker Desktop, wait until it is ready, run again. |
| "Docker could not start SearXNG ... port" | Another program uses port 8080. Close it, or change the port in `url` in `config.toml`. |
| "SearXNG is not answering" (web app) | Start SearXNG (section 1). |
| "Mistake in config.toml" | The message names the setting to fix. |
| "Blocked query" | The keyword looks like personal-ID harvesting. Use a normal topic. |
| A few downloads fail (429, SSL error) | The *remote website* refused or rate-limited — normal; other files still save. |
| Streamlit won't launch on this PC | Windows Application Control may block `streamlit.exe`; it runs fine on a normal machine. The command line still works. |
| "Search engine ... is refusing requests" | It is rate-limiting you. The scraper uses the other engines and retries it after about 3 minutes; if results stay low, wait and run again. |
| 0 results | Open the newest file in `logs\`: it shows what each engine answered. |
| Batch run does nothing | Check the query file parsed (the app previews the queries) and that types match. |
