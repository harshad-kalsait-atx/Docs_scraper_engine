# query_forge.py
 
A small Python script that **builds search queries for you**. You give it some words,
and it writes every combination of them as ready-to-click search links for Google,
Bing, DuckDuckGo, Brave, Startpage and Yandex.
 
No extra packages are needed, only Python 3.9 or newer.
 
---
 
## 1. What it does, in short
 
1. You give it **keywords**, plus optional extra terms, file types and sites.
2. It **mixes them** into every combination, for example:
```
"Employee ID" "5172"
"Employee ID" "5172" filetype:pdf
"Employee ID" "5172" filetype:pdf site:yourcompany.com
```
3. For each query it can:
   - print the search links in the terminal
   - make an **HTML page** with clickable links
   - save to **CSV** (opens in Excel) or **JSON**
   - **open** the searches in your browser
   - **fetch** the results through an official search API (optional)
 
---
 
## 2. Responsible use
 
This example searches for documents that mention an employee ID. Use it to check
whether **your own or your organisation's** documents have been made public by
mistake, and always keep searches on your own domain with `-s yourcompany.com`.
 
If you find exposed files with personal data:
- don't download or share them
- tell your IT or security team, or the site owner, so they can take them down
- you can also ask search engines to remove the results with their removal tools
 
Don't use this script to look up a particular person or to gather other people's
personal information.
 
---
 
## 3. Command-line options
 
| Option | What it does | Example |
|---|---|---|
| `-k`, `--keywords` | Main phrases, quoted automatically | `-k "Employee ID" "Emp ID"` |
| `-x`, `--extras` | Extra terms mixed with each keyword | `-x 5172` |
| `--max-extras N` | Max number of extra terms in one query (default 1) | `--max-extras 2` |
| `-f`, `--filetypes` | Adds `filetype:` | `-f pdf xlsx docx` |
| `-s`, `--sites` | Adds `site:` to keep searches on one website | `-s yourcompany.com` |
| `-n`, `--exclude` | Words to leave out (`-word`) | `-n sample template` |
| `--intitle` | Also makes `intitle:"keyword"` versions | `--intitle` |
| `-q`, `--query` | Runs your own exact queries as they are | `-q '"Employee ID" "5172" filetype:pdf'` |
| `-c`, `--config` | Uses a JSON settings file (template mode) | `-c config.json` |
| `--init` | Writes an example `config.json` | `--init` |
| `-e`, `--engines` | Which search engines to use | `-e google bing duckduckgo` |
| `--limit N` | Keeps only the first N queries | `--limit 20` |
| `--per-page N` | Results per page in Google/Bing links (default 20) | `--per-page 50` |
| `--quiet` | Prints only the queries, not the links | `--quiet` |
| `--html FILE` | Saves a clickable page | `--html results.html` |
| `--csv FILE` | Saves a spreadsheet | `--csv queries.csv` |
| `--json FILE` | Saves JSON | `--json queries.json` |
| `--open N` | Opens the first N searches in your browser | `--open 5` |
| `--open-engine NAME` | Engine used by `--open` (default: the first one) | `--open-engine bing` |
| `--delay SEC` | Seconds between opened tabs or API calls (default 3) | `--delay 5` |
| `--fetch brave/serpapi` | Gets real results through an API | `--fetch brave` |
| `--fetch-count N` | Results per query when fetching (default 10) | `--fetch-count 20` |
| `--fetch-out FILE` | Where fetched results are saved | `--fetch-out found.json` |
 
Engines available: `google`, `bing`, `duckduckgo`, `brave`, `startpage`, `yandex`.
If you don't use `-e`, it uses Google, Bing and DuckDuckGo.
 
---
 
## 4. Employee ID example, step by step
 
Replace `yourcompany.com` with your own domain.
 
### 4.1 One exact search
```bash
python query_forge.py -q '"Employee ID" "5172" filetype:pdf'
```
Output:
```
   1. "Employee ID" "5172" filetype:pdf
        google      https://www.google.com/search?q=%22Employee+ID%22+%225172%22+filetype%3Apdf&num=20
        bing        https://www.bing.com/search?q=...
        duckduckgo  https://duckduckgo.com/?q=...
```
 
### 4.2 Same search, only on your website
```bash
python query_forge.py -q '"Employee ID" "5172" filetype:pdf site:yourcompany.com'
```
or let the script add the site:
```bash
python query_forge.py -k "Employee ID" -x 5172 -f pdf -s yourcompany.com
```
 
### 4.3 Several ways of writing "Employee ID"
Documents may say "Emp ID", "Staff ID" and so on:
```bash
python query_forge.py -k "Employee ID" "Emp ID" "Staff ID" "Employee No" -x 5172 -s yourcompany.com
```
 
### 4.4 Several file types
```bash
python query_forge.py -k "Employee ID" "Emp ID" -x 5172 -f pdf xlsx xls docx csv -s yourcompany.com
```
 
### 4.5 Several sites (main site, subdomains, cloud storage)
```bash
python query_forge.py -k "Employee ID" -x 5172 -f pdf xlsx \
  -s yourcompany.com hr.yourcompany.com careers.yourcompany.com
```
Tip: `site:yourcompany.com` already covers all of its subdomains on Google.
 
### 4.6 Leave out unwanted results
```bash
python query_forge.py -k "Employee ID" -x 5172 -f pdf -s yourcompany.com -n sample template format
```
Adds `-"sample" -"template" -"format"` to every query.
 
### 4.7 Search in page titles too
```bash
python query_forge.py -k "Employee ID" -x 5172 -f pdf -s yourcompany.com --intitle
```
Adds versions like `intitle:"Employee ID" "5172" filetype:pdf site:yourcompany.com`.
 
### 4.8a Generate the employee number instead of typing it
 
Real employee IDs vary, so instead of one fixed number you can let the script make them.
 
```bash
# 20 random 4-digit IDs, searched in PDFs
python query_forge.py --phrase "Employee ID" --rand-num 4 --count 20 -f pdf
```
produces searches like:
```
"Employee ID" "3201" filetype:pdf
"Employee ID" "2033" filetype:pdf
...
```
 
Note the use of `--phrase` instead of `-k`. It does the same job but means you don't
have to put quotes inside quotes, which **breaks in Windows PowerShell**
(PowerShell removes the inner quotes, so `"Employee ID"` becomes two separate words).
 
Number options:
 
| Option | Meaning |
|---|---|
| `--rand-num 4` | generate random **4-digit** numbers |
| `--count 20` | how many random numbers to make (default 20) |
| `--num-range 1000 1999` | only use numbers in this inclusive range |
| `--sequential-num` | use **every** number in the range, not random (a full sweep) |
| `--seed 7` | get the **same** random numbers again next time |
| `--leading-zeros` | allow IDs like `0042` (pads to the digit width) |
| `--keep-repdigits` | keep `1111`, `2222`, ... (dropped by default) |
 
By default a 4-digit run uses the range 1000-9999, so `0000` never appears, and
all-same-digit numbers like `1111` are dropped. Use `--leading-zeros` if your real
IDs look like `0042`.
 
More examples:
```bash
# the same 50 IDs every time, across pdf + xlsx, only on your site
python query_forge.py --phrase "Employee ID" --rand-num 4 --count 50 --seed 7 -f pdf xlsx -s yourcompany.com
 
# sweep a known block of IDs, 1000..1200, no randomness
python query_forge.py --phrase "Employee ID" --rand-num 4 --num-range 1000 1200 --sequential-num -f pdf
 
# save 100 random ones as a clickable page
python query_forge.py --phrase "Employee ID" --rand-num 4 --count 100 -f pdf --html ids.html --quiet
```
 
**Careful with sweeps.** A full 4-digit sweep is up to ~9,000 numbers; times several
file types and engines that is tens of thousands of searches. Don't open or fetch that
many at once or the engines will block you. Use random `--count`, or a narrow
`--num-range`, and check with `--limit 20` first.
 
### 4.8 Two extra terms in one query
```bash
python query_forge.py -k "Employee ID" -x 5172 "Salary" "Payslip" --max-extras 2 -s yourcompany.com
```
Gives queries like `"Employee ID" "5172" "Payslip" site:yourcompany.com`.
 
### 4.9 Everything together, saved as a clickable page
```bash
python query_forge.py \
  -k "Employee ID" "Emp ID" "Staff ID" \
  -x 5172 \
  -f pdf xlsx docx \
  -s yourcompany.com \
  -n sample template \
  --intitle \
  -e google bing duckduckgo brave \
  --html employee_check.html --csv employee_check.csv --quiet
```
Open `employee_check.html` in your browser and click through the links.
Use the filter box at the top to find a query quickly.
 
### 4.10 Open searches in the browser automatically
```bash
python query_forge.py -k "Employee ID" -x 5172 -f pdf -s yourcompany.com --open 5 --delay 4
```
Opens the first 5 searches on the first engine, 4 seconds apart.
Use `--open-engine bing` to open them on Bing instead.
 
### 4.11 Fetch the results through an API (optional)
You need your own API key.
```bash
# Brave Search API
export BRAVE_API_KEY="your-key"
python query_forge.py -k "Employee ID" -x 5172 -f pdf -s yourcompany.com --fetch brave --fetch-out found.json
 
# Google results through SerpAPI
export SERPAPI_KEY="your-key"
python query_forge.py -k "Employee ID" -x 5172 -f pdf -s yourcompany.com --fetch serpapi
```
On Windows, use `set BRAVE_API_KEY=your-key` instead of `export`.
The results (title, link, snippet) are saved to the JSON file, and repeated links are counted once.
 
---
 
## 5. Template mode (config file)
 
For full control, write the patterns yourself.
 
```bash
python query_forge.py --init        # creates an example config.json
```
 
Change `config.json` to something like this:
```json
{
  "engines": ["google", "bing", "duckduckgo"],
  "variables": {
    "label": ["Employee ID", "Emp ID", "Staff ID"],
    "id":    ["5172"],
    "ft":    ["pdf", "xlsx", "docx"],
    "site":  ["yourcompany.com", "hr.yourcompany.com"]
  },
  "templates": [
    "{label|q} {id|q} filetype:{ft} site:{site}",
    "{label|or} {id|q} site:{site}",
    "intitle:{label|q} {id|q} site:{site}"
  ],
  "queries": [
    "\"Employee ID\" \"5172\" filetype:pdf site:yourcompany.com"
  ]
}
```
 
Run it:
```bash
python query_forge.py -c config.json --html results.html
```
 
How the placeholders work:
 
| Write | Meaning | Becomes |
|---|---|---|
| `{ft}` | each value, as it is | `pdf`, then `xlsx`, ... |
| `{label\|q}` | each value, in quotes | `"Employee ID"`, then `"Emp ID"`, ... |
| `{label\|or}` | all values in one OR group | `("Employee ID" OR "Emp ID" OR "Staff ID")` |
 
Every placeholder is combined with every other one. The first template above makes
3 labels × 1 id × 3 file types × 2 sites = **18 queries**.
The `queries` list holds exact queries that are used as they are.
 
You can use a config file and command-line options together. All queries are merged
and duplicates are removed.
 
---
 
## 6. Search operators you can use
 
| Operator | Meaning | Example |
|---|---|---|
| `"..."` | exact phrase | `"Employee ID"` |
| `filetype:` | file type | `filetype:pdf` |
| `site:` | only this website | `site:yourcompany.com` |
| `intitle:` | word in the page title | `intitle:"Employee ID"` |
| `inurl:` | word in the address | `inurl:hr` |
| `-word` | leave out | `-template` |
| `OR` | either one | `"Emp ID" OR "Staff ID"` |
| `after:` / `before:` | date range (Google only) | `after:2025-01-01` |
 
Notes:
- Don't put spaces around the colon. The script fixes `filetype : pdf` to `filetype:pdf` for you.
- Not every engine supports every operator. When one doesn't (for example `after:` on Bing),
  the script skips that engine for that query and prints `(skipped, unsupported operator: ...)`.
- For Yandex, `filetype:` is changed to `mime:` automatically.
 
---
 
## 7. Can I search with a regex like `Employee ID \d{4}`?
 
**Not directly inside the search box.** This is the single most important thing to
understand about web search, and it is the reason this script exists.
 
Google, Bing and DuckDuckGo do **not** support regular expressions in a query. There is
no way to type `Employee ID \d{4}` and have the engine match "any 4 digits". Their
operators (`"..."`, `site:`, `filetype:`, `intitle:`, ...) are the whole language, and
regex is not part of it. An engine treats `\d{4}` as the literal text `\d{4}`.
 
So there are only two honest ways to get "Employee ID followed by any 4-digit number":
 
**Option A - Generate the candidates (what this script does).**
You can't ask for "any 4 digits", so instead you make one search per possible number
and let the engine do exact-phrase matching:
```bash
python query_forge.py --phrase "Employee ID" --rand-num 4 --count 500 -f pdf
```
- Pro: works on any search engine, no API needed.
- Con: you trade one regex for hundreds or thousands of searches, and you can only
  sample, not cover every number, before the engine rate-limits you.
 
**Option B - Fetch results, then apply the regex yourself.**
Run a broad search through an **API** that returns text, then filter that text with a
real regex in Python. The regex runs on *your* machine over the titles and snippets the
API gives back, not inside the engine:
```python
import re, json
# after:  python query_forge.py --phrase "Employee ID" -f pdf --fetch brave --fetch-out found.json
pattern = re.compile(r"Employee ID\s*[:#-]?\s*\d{4}", re.IGNORECASE)
for group in json.load(open("found.json")):
    for hit in group["results"]:
        text = f"{hit.get('title','')} {hit.get('snippet','')}"
        if pattern.search(text):
            print(hit["url"], "->", pattern.search(text).group())
```
- Pro: you get the full power of regex (`\d{4}`, ranges, word boundaries, anything).
- Con: the regex only sees the short snippet the API returns, not the whole document.
  To match inside the file itself you would have to download and open each PDF, which is
  a separate (and much heavier) step.
 
**Where a regex *does* work:** regex is a tool for searching text you already have, not
for searching the live web. It is useful here only in Option B above, or if you first
download documents and then grep through them. The search engine itself stays
exact-match only.
 
A note for the write-up: this gap - "I want a pattern, but the engine only does exact
strings" - is exactly the pro/con trade-off worth documenting. Generating candidates is
cheap and universal but explodes in volume; API + regex is precise but limited to
snippets and needs a key. Neither lets you run a regex *inside* Google.
 
---
 
## 8. Good to know
 
- **Be gentle with the search engines.** Opening many searches quickly or loading Google's
  results pages from a script leads to CAPTCHAs, and automated scraping is against
  Google's terms. Use the HTML page or `--open` with a delay, or use `--fetch` with an API.
- **Start small.** Use `--limit 10` first to check that the queries look right.
- **Adding an engine:** add one entry to the `ENGINES` list at the top of the script,
  with its search URL and the operators it supports.
 