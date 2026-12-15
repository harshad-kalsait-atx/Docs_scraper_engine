"""Search SearXNG for files matching a keyword."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Callable, Iterable

import requests

from .config import (
    DEFAULT_ENGINES,
    FILE_TYPES,
    IMAGE_ENGINES,
    SEARCH_DELAY_SEC,
    SEARCH_TIMEOUT_SEC,
    SEARXNG_URL,
    USER_AGENT,
)
from .guard import check_query
from .validate import is_direct_file_url

MAX_PAGES = 5


class BlockedQueryError(ValueError):
    pass


@dataclass
class Result:
    keyword: str
    type: str
    title: str
    url: str
    snippet: str = ""
    engine: str = ""
    thumbnail: str = ""
    source_page: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _query_searxng(params: dict) -> list[dict]:
    resp = requests.get(
        SEARXNG_URL,
        params={**params, "format": "json"},
        timeout=SEARCH_TIMEOUT_SEC,
        headers={"User-Agent": USER_AGENT},
    )
    resp.raise_for_status()
    return resp.json().get("results", [])


def _search_documents(keyword: str, type_key: str, max_results: int, engines: str,
                      seen: set[str], log: Callable[[str], None]) -> list[Result]:
    ftype = FILE_TYPES[type_key]
    out: list[Result] = []
    # If the query already specifies a filetype (e.g. a query_forge dork), honour it
    # as-is instead of appending our own and producing "filetype:pdf filetype:pdf".
    has_filetype = "filetype:" in keyword.lower()
    exts = ("",) if has_filetype else ftype.extensions
    for ext in exts:
        for page in range(1, MAX_PAGES + 1):
            if len(out) >= max_results:
                return out
            q = keyword if has_filetype else f"{keyword} filetype:{ext}"
            log(f"Searching {q!r} (page {page})")
            try:
                items = _query_searxng({"q": q, "engines": engines, "pageno": page})
            except requests.RequestException as exc:
                log(f"Search failed: {exc}")
                break
            new = 0
            for item in items:
                url = (item.get("url") or "").strip()
                if url in seen or not is_direct_file_url(url, ftype):
                    continue
                seen.add(url)
                new += 1
                out.append(Result(keyword, type_key, item.get("title", ""), url,
                                  item.get("content", ""), item.get("engine", "")))
                if len(out) >= max_results:
                    break
            time.sleep(SEARCH_DELAY_SEC)
            if not items or new == 0:
                break
    return out


def _search_images(keyword: str, max_results: int, seen: set[str],
                   log: Callable[[str], None]) -> list[Result]:
    out: list[Result] = []
    for page in range(1, MAX_PAGES + 1):
        if len(out) >= max_results:
            break
        log(f"Searching images for {keyword!r} (page {page})")
        try:
            items = _query_searxng({"q": keyword, "categories": "images",
                                    "engines": IMAGE_ENGINES, "pageno": page})
        except requests.RequestException as exc:
            log(f"Image search failed: {exc}")
            break
        new = 0
        for item in items:
            url = (item.get("img_src") or "").strip()
            if url.startswith("//"):
                url = "https:" + url
            if not url.startswith(("http://", "https://")) or url in seen:
                continue
            seen.add(url)
            new += 1
            out.append(Result(keyword, "image", item.get("title", ""), url,
                              item.get("content", ""), item.get("engine", ""),
                              item.get("thumbnail_src") or url, item.get("url", "")))
            if len(out) >= max_results:
                break
        time.sleep(SEARCH_DELAY_SEC)
        if not items or new == 0:
            break
    return out


def _validate_types(types: list[str]) -> None:
    for t in types:
        if t not in FILE_TYPES:
            raise ValueError(f"Unknown type {t!r}. Choose from: {', '.join(FILE_TYPES)}")


def _run_one(keyword: str, types: list[str], max_results: int, engines: str,
             seen: set[str], log: Callable[[str], None]) -> list[Result]:
    results: list[Result] = []
    for t in types:
        if t == "image":
            results += _search_images(keyword, max_results, seen, log)
        else:
            results += _search_documents(keyword, t, max_results, engines, seen, log)
    return results


def search(keyword: str, types: Iterable[str], max_results: int = 20,
           engines: str = DEFAULT_ENGINES,
           log: Callable[[str], None] = print) -> list[Result]:
    """Search for each requested file type; up to max_results per type."""
    keyword = keyword.strip()
    if not keyword:
        raise ValueError("Keyword is empty.")
    reason = check_query(keyword)
    if reason:
        raise BlockedQueryError(reason)

    types = list(types)
    _validate_types(types)
    return _run_one(keyword, types, max_results, engines, set(), log)


def search_queries(queries: Iterable[str], types: Iterable[str], max_results: int = 20,
                   engines: str = DEFAULT_ENGINES,
                   log: Callable[[str], None] = print) -> tuple[list[Result], list[str]]:
    """Run several queries (e.g. generated by query_forge) and pool the results.

    Blocked queries are skipped (not fatal). Returns (results, skipped_messages).
    URLs are de-duplicated across every query via one shared ``seen`` set.
    """
    types = list(types)
    _validate_types(types)
    seen: set[str] = set()
    results: list[Result] = []
    skipped: list[str] = []
    for q in queries:
        q = q.strip()
        if not q:
            continue
        reason = check_query(q)
        if reason:
            skipped.append(f"{q!r}: {reason}")
            log(f"Skipped {q!r}: {reason}")
            continue
        results += _run_one(q, types, max_results, engines, seen, log)
    return results, skipped
