"""Load queries produced by keyword_generation/query_forge.py.

query_forge writes queries in a few shapes; this reads all of them and returns a
plain list of query strings, de-duplicated, ready to feed into search().

Supported inputs:
  * JSON from `query_forge.py --json FILE`  -> [{"query": "...", "urls": {...}}, ...]
  * JSON list of plain strings              -> ["q1", "q2", ...]
  * JSON object with a "queries" list       -> {"queries": ["q1", ...]}
  * CSV from `query_forge.py --csv FILE`     -> header row with a "query" column
"""

from __future__ import annotations

import csv
import json
import os

# Keep batches small: query_forge can emit thousands of variations, but each one
# is a separate SearXNG request. Running more invites rate-limits / CAPTCHAs.
MAX_BATCH_QUERIES = 50


def _dedupe(queries: list[str]) -> list[str]:
    seen, out = set(), []
    for q in queries:
        q = q.strip()
        key = q.lower()
        if q and key not in seen:
            seen.add(key)
            out.append(q)
    return out


def _from_json(data: object) -> list[str]:
    if isinstance(data, dict):
        data = data.get("queries", [])
    if not isinstance(data, list):
        raise ValueError("JSON must be a list of queries or an object with a 'queries' list.")
    out: list[str] = []
    for item in data:
        if isinstance(item, str):
            out.append(item)
        elif isinstance(item, dict) and isinstance(item.get("query"), str):
            out.append(item["query"])
    return out


def _from_csv(text: str) -> list[str]:
    reader = csv.DictReader(text.splitlines())
    if reader.fieldnames and "query" in reader.fieldnames:
        return [row["query"] for row in reader if row.get("query")]
    # No header named "query": fall back to the first column of each row.
    rows = list(csv.reader(text.splitlines()))
    return [r[0] for r in rows[1:] if r]  # skip header row


def load_queries_text(text: str, filename: str = "") -> list[str]:
    """Parse query text whose format is inferred from content or filename."""
    stripped = text.lstrip()
    is_json = filename.lower().endswith(".json") or stripped[:1] in "[{"
    queries = _from_json(json.loads(text)) if is_json else _from_csv(text)
    return _dedupe(queries)


def load_queries_file(path: str) -> list[str]:
    if not os.path.exists(path):
        raise FileNotFoundError(f"Query file not found: {path}")
    with open(path, encoding="utf-8") as f:
        return load_queries_text(f.read(), path)
