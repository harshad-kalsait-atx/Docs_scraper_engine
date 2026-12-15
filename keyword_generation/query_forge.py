#!/usr/bin/env python3
"""
query_forge.py - Generate search-query variations/combinations (Google-dork style)
and run them across multiple search engines.

Examples of what it produces:
    "machine learning model" "45B"
    "machine learning model" filetype:pdf
    "large language model" "70B" site:arxiv.org
    intitle:"neural network" filetype:pptx -tutorial

USAGE
-----
1) Quick mode (no config file):
    python query_forge.py -k "machine learning model" "LLM" -x 45B 70B -f pdf pptx -s arxiv.org

2) Template mode (full control) with a JSON config:
    python query_forge.py --init                 # writes example config.json
    python query_forge.py -c config.json         # print queries + URLs
    python query_forge.py -c config.json --html results.html   # clickable page
    python query_forge.py -c config.json --csv queries.csv --json queries.json
    python query_forge.py -c config.json --open 10 --delay 4    # open first 10 in browser

3) Fetch actual results through an official API (optional):
    export BRAVE_API_KEY=...    then  --fetch brave
    export SERPAPI_KEY=...      then  --fetch serpapi   (Google results via SerpAPI)

No third-party packages needed (standard library only).
"""

from __future__ import annotations

import argparse
import csv
import html
import itertools
import json
import os
import random
import re
import sys
import time
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass, field, asdict

# ---------------------------------------------------------------------------
# Search engines: URL template + which operators they understand
# ---------------------------------------------------------------------------
ENGINES = {
    "google": {
        "url": "https://www.google.com/search?q={q}&num={n}",
        "ops": {"site", "filetype", "ext", "intitle", "allintitle", "inurl",
                "allinurl", "intext", "before", "after", "related"},
    },
    "bing": {
        "url": "https://www.bing.com/search?q={q}&count={n}",
        "ops": {"site", "filetype", "ext", "intitle", "inurl", "inbody",
                "contains", "language", "loc"},
    },
    "duckduckgo": {
        "url": "https://duckduckgo.com/?q={q}",
        "ops": {"site", "filetype", "intitle", "inurl"},
    },
    "brave": {
        "url": "https://search.brave.com/search?q={q}",
        "ops": {"site", "filetype", "ext", "intitle", "inurl", "inbody",
                "inpage", "lang", "loc"},
    },
    "startpage": {  # Google-backed, privacy front end
        "url": "https://www.startpage.com/do/search?q={q}",
        "ops": {"site", "filetype", "intitle", "inurl"},
    },
    "yandex": {
        "url": "https://yandex.com/search/?text={q}",
        "ops": {"site", "mime", "inurl", "title", "host", "lang", "date"},
        # Yandex uses different names for some operators
        "translate": {"filetype": "mime", "ext": "mime", "intitle": "title"},
    },
}

OPERATOR_RE = re.compile(r'(?<![\w"])(-?)([a-z]+)\s*:\s*', re.IGNORECASE)


# ---------------------------------------------------------------------------
# Query building helpers
# ---------------------------------------------------------------------------
def quote(term: str) -> str:
    """Wrap a term in quotes for exact-match, unless it's already quoted/an operator."""
    term = term.strip()
    if not term:
        return ""
    if term.startswith('"') and term.endswith('"'):
        return term
    if OPERATOR_RE.match(term) or term.startswith("-") or term.upper() == "OR":
        return term
    return f'"{term}"'


def normalize(query: str) -> str:
    """Fix common mistakes: 'filetype : pdf' -> 'filetype:pdf', collapse spaces."""
    query = OPERATOR_RE.sub(lambda m: f"{m.group(1)}{m.group(2).lower()}:", query)
    return re.sub(r"\s+", " ", query).strip()


def operators_in(query: str) -> set[str]:
    return {m.group(2).lower() for m in OPERATOR_RE.finditer(query)}


def adapt_for_engine(query: str, engine: str) -> str | None:
    """Translate operators an engine names differently; return None if unsupported."""
    spec = ENGINES[engine]
    for src, dst in spec.get("translate", {}).items():
        query = re.sub(rf"(?<![\w\"]){src}:", f"{dst}:", query)
    unsupported = operators_in(query) - spec["ops"]
    return None if unsupported else query


def any_of(terms: list[str]) -> str:
    """("a" OR "b" OR "c") - lets one query cover several synonyms."""
    parts = [quote(t) for t in terms if t.strip()]
    return parts[0] if len(parts) == 1 else "(" + " OR ".join(parts) + ")"


# ---------------------------------------------------------------------------
# Generation strategies
# ---------------------------------------------------------------------------
def expand_templates(templates: list[str], variables: dict[str, list[str]]) -> list[str]:
    """
    Template mode. Each {name} placeholder is replaced by every value of
    variables[name]; all placeholder combinations are produced (cartesian product).
        template:  '"{topic}" "{size}" filetype:{ft}'
        variables: topic=[A,B], size=[45B,70B], ft=[pdf]
        -> 4 queries
    Special forms:
        {name|q}    -> value wrapped in quotes automatically
        {name|or}   -> all values joined as ("v1" OR "v2" ...), not expanded
    """
    out: list[str] = []
    ph_re = re.compile(r"\{(\w+)(?:\|(\w+))?\}")
    for tpl in templates:
        placeholders = ph_re.findall(tpl)
        expand_names = sorted({n for n, mod in placeholders if mod != "or"})
        missing = [n for n, _ in placeholders if n not in variables]
        if missing:
            print(f"[warn] template {tpl!r}: unknown variable(s) {missing} - skipped",
                  file=sys.stderr)
            continue
        value_lists = [variables[n] for n in expand_names]
        for combo in itertools.product(*value_lists) if value_lists else [()]:
            binding = dict(zip(expand_names, combo))

            def repl(m: re.Match) -> str:
                name, mod = m.group(1), m.group(2)
                if mod == "or":
                    return any_of(variables[name])
                val = binding[name]
                return quote(val) if mod == "q" else val

            out.append(normalize(ph_re.sub(repl, tpl)))
    return out


def auto_generate(keywords: list[str], extras: list[str], filetypes: list[str],
                  sites: list[str], excludes: list[str], intitle: bool,
                  max_extras: int) -> list[str]:
    """
    Quick mode. Builds every sensible combination of:
        keyword  x  (0..max_extras extra terms)  x  (no filetype | each filetype)
                 x  (no site | each site)  [+ intitle variants] [+ exclusions]
    """
    extra_sets = [()]
    for r in range(1, max_extras + 1):
        extra_sets += list(itertools.combinations(extras, r))
    ft_opts = [None] + filetypes
    site_opts = [None] + sites
    excl = " ".join(f"-{quote(e)}" for e in excludes)

    out = []
    for kw, ex, ft, site in itertools.product(keywords, extra_sets, ft_opts, site_opts):
        heads = [quote(kw)] + ([f"intitle:{quote(kw)}"] if intitle else [])
        for head in heads:
            parts = [head, *(quote(e) for e in ex)]
            if ft:
                parts.append(f"filetype:{ft}")
            if site:
                parts.append(f"site:{site}")
            if excl:
                parts.append(excl)
            out.append(normalize(" ".join(parts)))
    return out


def generate_numbers(digits: int, count: int | None, low: int | None,
                     high: int | None, sequential: bool, seed: int | None,
                     keep_leading_zeros: bool, drop_repdigits: bool) -> list[str]:
    """
    Make a list of number strings to search as employee IDs.

    - digits:      how many digits, e.g. 4 -> range 0000..9999
    - low/high:    override the range (inclusive); if unset, derived from digits
    - sequential:  return every number in range (a full sweep) instead of random
    - count:       how many random numbers to pick (random mode only)
    - seed:        fix the randomness so you get the same set again
    - keep_leading_zeros: pad to `digits` width, so 42 -> "0042"
    - drop_repdigits:     skip 0000, 1111, ... (all-same-digit, not real IDs)
    """
    if low is None:
        low = 0 if keep_leading_zeros else 10 ** (digits - 1)
    if high is None:
        high = 10 ** digits - 1

    def valid(n: int) -> bool:
        s = f"{n:0{digits}d}" if keep_leading_zeros else str(n)
        if n == 0:                                   # 0000 is never an ID
            return False
        if drop_repdigits and len(set(s)) == 1:      # 1111, 2222, ...
            return False
        return True

    rng = random.Random(seed)
    if sequential:
        pool = [n for n in range(low, high + 1) if valid(n)]
    else:
        count = count or 20
        pool, seen, universe = [], set(), high - low + 1
        # sample without repeats until we have `count` valid numbers
        attempts = 0
        while len(pool) < count and len(seen) < universe and attempts < universe * 5:
            n = rng.randint(low, high)
            attempts += 1
            if n in seen:
                continue
            seen.add(n)
            if valid(n):
                pool.append(n)

    return [f"{n:0{digits}d}" if keep_leading_zeros else str(n) for n in pool]


def dedupe(queries: list[str]) -> list[str]:
    seen, result = set(), []
    for q in queries:
        key = q.lower()
        if key not in seen:
            seen.add(key)
            result.append(q)
    return result


# ---------------------------------------------------------------------------
# URL building / output
# ---------------------------------------------------------------------------
@dataclass
class Row:
    query: str
    urls: dict[str, str] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)  # engines lacking an operator


def build_rows(queries: list[str], engines: list[str], per_page: int) -> list[Row]:
    rows = []
    for q in queries:
        row = Row(q)
        for e in engines:
            adapted = adapt_for_engine(q, e)
            if adapted is None:
                row.skipped.append(e)
                continue
            row.urls[e] = ENGINES[e]["url"].format(
                q=urllib.parse.quote_plus(adapted), n=per_page)
        rows.append(row)
    return rows


def write_csv(rows: list[Row], engines: list[str], path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["query", *engines])
        for r in rows:
            w.writerow([r.query, *(r.urls.get(e, "") for e in engines)])


def write_json(rows: list[Row], path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump([asdict(r) for r in rows], f, indent=2, ensure_ascii=False)


def write_html(rows: list[Row], engines: list[str], path: str) -> None:
    """A clickable page: one row per query, one link per engine, with a filter box."""
    body = []
    for i, r in enumerate(rows, 1):
        links = " ".join(
            f'<a href="{html.escape(r.urls[e])}" target="_blank" rel="noopener">{e}</a>'
            if e in r.urls else f'<span class="na" title="operator unsupported">{e}</span>'
            for e in engines)
        body.append(f"<tr><td>{i}</td><td><code>{html.escape(r.query)}</code></td>"
                    f"<td>{links}</td></tr>")
    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Search queries ({len(rows)})</title><style>
body{{font:14px system-ui,sans-serif;margin:24px;color:#222}}
input{{width:100%;padding:8px;margin-bottom:12px;font-size:14px}}
table{{border-collapse:collapse;width:100%}}
td{{border-bottom:1px solid #eee;padding:6px 8px;vertical-align:top}}
code{{background:#f5f5f5;padding:2px 4px;border-radius:3px}}
a{{margin-right:10px}} a:visited{{color:#888}} .na{{color:#ccc;margin-right:10px}}
</style></head><body>
<h2>{len(rows)} queries</h2>
<input id="f" placeholder="Filter queries..." oninput="
 for(const tr of document.querySelectorAll('tbody tr'))
  tr.style.display=tr.textContent.toLowerCase().includes(this.value.toLowerCase())?'':'none'">
<table><tbody>{''.join(body)}</tbody></table></body></html>"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)


# ---------------------------------------------------------------------------
# Optional: fetch real results through official APIs (no HTML scraping)
# ---------------------------------------------------------------------------
def _get_json(url: str, headers: dict[str, str]) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "query-forge/1.0", **headers})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)


def fetch_brave(query: str, count: int) -> list[dict]:
    key = os.environ.get("BRAVE_API_KEY")
    if not key:
        sys.exit("Set BRAVE_API_KEY to use --fetch brave")
    url = ("https://api.search.brave.com/res/v1/web/search?"
           + urllib.parse.urlencode({"q": query, "count": min(count, 20)}))
    data = _get_json(url, {"X-Subscription-Token": key, "Accept": "application/json"})
    return [{"title": r.get("title"), "url": r.get("url"),
             "snippet": r.get("description")}
            for r in data.get("web", {}).get("results", [])]


def fetch_serpapi(query: str, count: int) -> list[dict]:
    key = os.environ.get("SERPAPI_KEY")
    if not key:
        sys.exit("Set SERPAPI_KEY to use --fetch serpapi")
    url = "https://serpapi.com/search.json?" + urllib.parse.urlencode(
        {"engine": "google", "q": query, "num": count, "api_key": key})
    data = _get_json(url, {})
    return [{"title": r.get("title"), "url": r.get("link"), "snippet": r.get("snippet")}
            for r in data.get("organic_results", [])]


FETCHERS = {"brave": (fetch_brave, "brave"), "serpapi": (fetch_serpapi, "google")}


def run_fetch(queries: list[str], backend: str, count: int, delay: float,
              out_path: str) -> None:
    fn, engine_rules = FETCHERS[backend]
    results, seen_urls = [], set()
    for i, q in enumerate(queries, 1):
        adapted = adapt_for_engine(q, engine_rules)
        if adapted is None:
            print(f"[{i}/{len(queries)}] skip (unsupported operator): {q}")
            continue
        try:
            hits = fn(adapted, count)
        except Exception as exc:  # network/API errors shouldn't kill the batch
            print(f"[{i}/{len(queries)}] ERROR {exc}: {q}", file=sys.stderr)
            hits = []
        new = [h for h in hits if h["url"] not in seen_urls]
        seen_urls.update(h["url"] for h in hits)
        print(f"[{i}/{len(queries)}] {len(hits)} hits ({len(new)} new): {q}")
        results.append({"query": q, "results": hits})
        time.sleep(delay)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\nSaved {len(seen_urls)} unique URLs from {len(results)} queries -> {out_path}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
EXAMPLE_CONFIG = {
    "engines": ["google", "bing", "duckduckgo", "brave"],
    "variables": {
        "topic": ["machine learning model", "large language model", "neural network"],
        "size": ["45B", "70B", "175B"],
        "ft": ["pdf", "pptx", "docx"],
        "site": ["arxiv.org", "github.com", "huggingface.co"],
        "year": ["2024", "2025", "2026"],
    },
    "templates": [
        "{topic|q} {size|q}",
        "{topic|q} filetype:{ft}",
        "{topic|q} {size|q} filetype:pdf",
        "{topic|q} site:{site}",
        "intitle:{topic|q} {year} filetype:pdf",
        "{topic|or} {size|q} -tutorial",
        "{topic|q} \"benchmark\" after:2025-01-01",
    ],
}


def main() -> None:
    p = argparse.ArgumentParser(description="Generate & run search query combinations.",
                                formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog=__doc__.split("USAGE")[1])
    p.add_argument("-c", "--config", help="JSON config with variables + templates")
    p.add_argument("--init", action="store_true", help="write example config.json and exit")
    # quick mode
    p.add_argument("-k", "--keywords", nargs="+", default=[], help="main phrases")
    p.add_argument("--phrase", nargs="+", default=[],
                   help="same as --keywords; avoids nested quotes in PowerShell")
    p.add_argument("-x", "--extras", nargs="+", default=[], help="extra terms to combine")
    # number / employee-ID generation
    p.add_argument("--rand-num", type=int, metavar="DIGITS",
                   help="generate random numbers of this many digits (e.g. 4) as extra terms")
    p.add_argument("--count", type=int, default=20,
                   help="how many random numbers to generate (default 20)")
    p.add_argument("--num-range", nargs=2, type=int, metavar=("LOW", "HIGH"),
                   help="restrict numbers to this inclusive range, e.g. 1000 1999")
    p.add_argument("--sequential-num", action="store_true",
                   help="use every number in range (a full sweep) instead of random")
    p.add_argument("--seed", type=int, help="fix randomness so you get the same numbers again")
    p.add_argument("--leading-zeros", action="store_true",
                   help="allow IDs like 0042 (pads to the digit width)")
    p.add_argument("--keep-repdigits", action="store_true",
                   help="keep 1111, 2222, ... (dropped by default)")
    p.add_argument("-f", "--filetypes", nargs="+", default=[], help="e.g. pdf pptx")
    p.add_argument("-s", "--sites", nargs="+", default=[], help="e.g. arxiv.org")
    p.add_argument("-n", "--exclude", nargs="+", default=[], help="terms to exclude (-term)")
    p.add_argument("--intitle", action="store_true", help="also add intitle: variants")
    p.add_argument("--max-extras", type=int, default=1,
                   help="max extra terms combined per query (default 1)")
    p.add_argument("-q", "--query", nargs="+", default=[],
                   help="literal queries to include as-is")
    # engines / output
    p.add_argument("-e", "--engines", nargs="+", choices=list(ENGINES),
                   help="engines to build URLs for (default: google bing duckduckgo)")
    p.add_argument("--per-page", type=int, default=20)
    p.add_argument("--limit", type=int, help="only keep first N queries")
    p.add_argument("--csv"); p.add_argument("--json"); p.add_argument("--html")
    p.add_argument("--quiet", action="store_true", help="don't print URLs, only queries")
    p.add_argument("--open", type=int, metavar="N", help="open first N queries in browser")
    p.add_argument("--open-engine", default=None, help="engine used for --open")
    p.add_argument("--delay", type=float, default=3.0,
                   help="seconds between opened tabs / API calls (be polite)")
    p.add_argument("--fetch", choices=list(FETCHERS), help="fetch results via an API")
    p.add_argument("--fetch-count", type=int, default=10)
    p.add_argument("--fetch-out", default="results.json")
    a = p.parse_args()

    if a.init:
        with open("config.json", "w", encoding="utf-8") as f:
            json.dump(EXAMPLE_CONFIG, f, indent=2)
        print("Wrote config.json - edit it, then run: python query_forge.py -c config.json")
        return

    queries: list[str] = []
    engines = a.engines
    if a.config:
        with open(a.config, encoding="utf-8") as f:
            cfg = json.load(f)
        queries += expand_templates(cfg.get("templates", []), cfg.get("variables", {}))
        queries += [normalize(q) for q in cfg.get("queries", [])]
        engines = engines or cfg.get("engines")
    keywords = a.keywords + a.phrase
    extras = list(a.extras)
    if a.rand_num:
        low, high = (a.num_range or (None, None))
        numbers = generate_numbers(
            digits=a.rand_num, count=a.count, low=low, high=high,
            sequential=a.sequential_num, seed=a.seed,
            keep_leading_zeros=a.leading_zeros,
            drop_repdigits=not a.keep_repdigits)
        print(f"[info] generated {len(numbers)} numbers, e.g. "
              f"{', '.join(numbers[:8])}{' ...' if len(numbers) > 8 else ''}\n")
        extras += numbers
    if keywords:
        queries += auto_generate(keywords, extras, a.filetypes, a.sites,
                                 a.exclude, a.intitle, a.max_extras)
    queries += [normalize(q) for q in a.query]
    if not queries:
        p.error("give --config, --keywords/--phrase or --query (or run --init)")

    queries = dedupe(queries)
    if a.limit:
        queries = queries[: a.limit]
    engines = engines or ["google", "bing", "duckduckgo"]
    rows = build_rows(queries, engines, a.per_page)

    for i, r in enumerate(rows, 1):
        print(f"{i:>4}. {r.query}")
        if not a.quiet:
            for e, u in r.urls.items():
                print(f"        {e:<11} {u}")
            if r.skipped:
                print(f"        (skipped, unsupported operator: {', '.join(r.skipped)})")
    print(f"\n{len(rows)} queries x {len(engines)} engines")

    if a.csv:
        write_csv(rows, engines, a.csv); print(f"CSV  -> {a.csv}")
    if a.json:
        write_json(rows, a.json); print(f"JSON -> {a.json}")
    if a.html:
        write_html(rows, engines, a.html); print(f"HTML -> {a.html}")

    if a.open:
        eng = a.open_engine or engines[0]
        targets = [r.urls[eng] for r in rows if eng in r.urls][: a.open]
        print(f"Opening {len(targets)} tabs on {eng} ({a.delay}s apart)...")
        for u in targets:
            webbrowser.open_new_tab(u)
            time.sleep(a.delay)

    if a.fetch:
        run_fetch(queries, a.fetch, a.fetch_count, a.delay, a.fetch_out)


if __name__ == "__main__":
    main()