"""Load a list of keywords from a text, JSON or CSV file.

Supported inputs:
  * TXT, one keyword per line; blank lines and lines starting with # are ignored
  * JSON list of strings                    -> ["q1", "q2", ...]
  * JSON object with a list                 -> {"keywords": [...]} or {"queries": [...]}
  * JSON from `query_forge.py --json FILE`  -> [{"query": "...", "urls": {...}}, ...]
  * CSV with a "query" or "keyword" column (e.g. `query_forge.py --csv FILE`);
    without such a header, the first column of every row is used
"""

from __future__ import annotations

import csv
import json
import os

KEYWORD_FILE_EXTENSIONS = (".txt", ".json", ".csv")
_COLUMNS = ("query", "queries", "keyword", "keywords")


def dedupe(queries: list[str]) -> list[str]:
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
        data = next((data[k] for k in _COLUMNS if k in data), None)
    if not isinstance(data, list):
        raise ValueError("JSON must be a list of keywords, or an object with a 'keywords' list.")
    out: list[str] = []
    for item in data:
        if isinstance(item, dict):
            item = next((item[k] for k in _COLUMNS if k in item), None)
        if isinstance(item, str):
            out.append(item)
    return out


def _from_csv(text: str) -> list[str]:
    rows = [r for r in csv.reader(text.splitlines()) if r]
    if not rows:
        return []
    header = [c.strip().lower() for c in rows[0]]
    for name in _COLUMNS:
        if name in header:
            i = header.index(name)
            return [r[i] for r in rows[1:] if len(r) > i]
    return [r[0] for r in rows]


def _from_txt(text: str) -> list[str]:
    return [line for line in text.splitlines() if not line.lstrip().startswith("#")]


def load_queries_text(text: str, filename: str = "") -> list[str]:
    """Parse keyword text; the format comes from the filename, else from the content."""
    name = filename.lower()
    if name.endswith(".txt"):
        queries = _from_txt(text)
    elif name.endswith(".json") or text.lstrip()[:1] in ("[", "{"):
        try:
            queries = _from_json(json.loads(text))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{filename or 'The text'} is not valid JSON: {exc}") from exc
    else:
        queries = _from_csv(text)
    return dedupe(queries)


def load_queries_bytes(data: bytes, filename: str = "") -> list[str]:
    """Like load_queries_text, but also copes with the encodings Windows tools write."""
    utf16 = data.startswith((b"\xff\xfe", b"\xfe\xff"))
    try:
        text = data.decode("utf-16" if utf16 else "utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{filename or 'The file'} is not UTF-8 text. Re-save it as UTF-8.") from exc
    return load_queries_text(text, filename)


def load_queries_file(path: str) -> list[str]:
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Keyword file not found: {path}")
    with open(path, "rb") as f:
        return load_queries_bytes(f.read(), path)
