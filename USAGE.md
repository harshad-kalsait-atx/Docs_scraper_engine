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

Needs Python 3.10+ and Docker (for SearXNG).

---

## 1. Start SearXNG (required every time)

Nothing works unless the search engine is running on **http://localhost:8080**.
SearXNG runs from its Docker image, using the config in `searxng/`:

```powershell
docker run --rm -d --name searxng -p 8080:8080 -v "${PWD}\searxng:/etc/searxng" searxng/searxng
```

**Check it's up** before searching:

```powershell
Invoke-WebRequest "http://localhost:8080/search?q=test&format=json" -UseBasicParsing | Select-Object StatusCode
```

A `200` status means you're ready. "Connection refused" means SearXNG isn't running.
Stop it later with: `docker stop searxng`.

---

## 2. Use it — three ways

### A) Web app (easiest, best for a demo)

```powershell
streamlit run docs_scraper/app.py
```

1. Keep mode on **"Single keyword"**.
2. Type a keyword, e.g. `machine learning lecture notes`.
3. Pick file types (PDF, Images, Word, PowerPoint, Excel, Text/CSV, ZIP).
4. Set results per type, click **Search**.
5. Results show in a tab per type (images as thumbnails). Tick rows and
   **Download selected**, or **Download all**, then grab the **ZIP** of saved files.

### B) Command line (good for scripting / repeatable runs)

```powershell
python -m docs_scraper.cli "machine learning lecture notes" --types pdf,image,ppt --max 10 --download
```

- `--types` : any of `pdf,image,word,ppt,excel,text,archive` or `all`
- `--max`   : max results per type
- `--download` : actually download the files (omit to only list links)
- `--out DIR`  : where to save (default `downloads\`)

Files land in `downloads\<keyword>\<type>\`, with `results.json`/`results.csv` (what was
found) and `manifest.json`/`manifest.csv` (what was downloaded, with sizes and checksums).

### C) Batch mode — many queries from query_forge

Use this when one keyword isn't enough. **Step 1: generate the queries.**

```powershell
python keyword_generation\query_forge.py -k "neural network" "deep learning" -f pdf pptx --json test_queries.json --quiet
```

This writes `test_queries.json` (a list of query strings). See `keyword_generation\README.md`
for all its options (synonyms, sites with `-s`, exclusions, etc.).

**Step 2: run that file through the scraper.**

```powershell
python -m docs_scraper.cli --queries-file test_queries.json --types pdf,ppt --max 5 --download
```

Or in the web app: switch to **"Query file (from query_forge)"**, upload the file,
review the parsed queries, then **Search**.

> **Keep batches small.** query_forge can produce thousands of variations. The scraper runs
> at most **50 per batch** (`MAX_BATCH_QUERIES` in `query_loader.py`), with a 2.5-second pause
> between requests, so SearXNG and the upstream engines don't rate-limit or CAPTCHA you.

---

## 3. What the tool protects against

- **Personal-ID guard:** queries that look like attempts to harvest identity documents
  (Aadhaar, PAN, SSN, etc. with number fragments) are refused — single and batch mode alike.
- **File validation:** every download is checked by its real file signature, so HTML error
  pages and mislabelled files are rejected.
- **De-duplication:** identical files (same SHA-256) are saved only once.
- **Size cap:** files above 25 MB are skipped.

---

## 4. Full test run (verify the whole setup)

With SearXNG running (step 1) and the venv active:

```powershell
# 1. single keyword, list only (fast sanity check)
python -m docs_scraper.cli "machine learning lecture notes" --types pdf --max 5

# 2. single keyword with download
python -m docs_scraper.cli "data structures notes" --types pdf,ppt --max 3 --download

# 3. guard works (should print "Blocked" and exit)
python -m docs_scraper.cli '"aadhar" "1234"'

# 4. batch mode
python keyword_generation\query_forge.py -k "neural network" "deep learning" -f pdf --json test_queries.json --quiet
python -m docs_scraper.cli --queries-file test_queries.json --types pdf --max 3 --download

# 5. web app (opens in browser)
streamlit run docs_scraper/app.py
```

Clean up test artifacts afterwards: `del test_queries.json` and `Remove-Item downloads -Recurse`.

---

## 5. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| "Connection refused" / "Is SearXNG running?" | Start SearXNG (section 1) and re-check port 8080. |
| "Blocked query" | The keyword looks like personal-ID harvesting. Use a normal topic. |
| A few downloads fail (429, SSL error) | The *remote website* refused or rate-limited — normal; other files still save. |
| Streamlit won't launch on this PC | Windows Application Control may block `streamlit.exe`; it runs fine on a normal machine. The command line still works. |
| Batch run does nothing | Check the query file parsed (the app previews the queries) and that types match. |
