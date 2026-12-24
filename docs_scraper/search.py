"""Search SearXNG for files matching a keyword."""

from __future__ import annotations

import re
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from typing import Callable, Iterable

import requests

from .config import (
    DEFAULT_ENGINES,
    ENGINE_REST_SEC,
    EXTENSION_TO_TYPE,
    FILE_TYPES,
    IMAGE_ENGINES,
    SEARCH_DELAY_SEC,
    SEARCH_TIMEOUT_SEC,
    SEARCH_WORKERS,
    SEARXNG_URL,
    USER_AGENT,
)
from .guard import check_query
from .runlog import explain_error, logger
from .searxng import installed_engines
from .validate import is_direct_file_url

MAX_PAGES = 5

_FILETYPE_OP = re.compile(r"\bfiletype:\s*\.?(\w+)", re.IGNORECASE)
# SearXNG's words for "this engine is refusing us"; asking again only makes it worse.
_REFUSALS = ("captcha", "too many requests", "access denied", "suspended")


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


def _direct_url(url: str) -> str:
    """GitHub's /blob/ links show a web page around the file; /raw/ is the file itself."""
    return re.sub(r"^(https?://github\.com/[^/]+/[^/]+)/blob/", r"\1/raw/", url)


class _Searcher:
    """State shared by the search threads of one run."""

    def __init__(self, engines: str, max_results: int, types: set[str]):
        self.max_results = max_results
        self._lock = threading.Lock()
        self._seen: set[str] = set()
        self._next_slot: dict[str, float] = {}
        self._resting: dict[str, float] = {}  # blocked engine -> when to try it again

        self._requests: Counter[str] = Counter()  # per engine
        self._links: Counter[str] = Counter()
        self._problems: dict[str, set[str]] = defaultdict(set)

        installed = installed_engines()
        self.engines = self._available(engines, installed) if types - {"image"} else []
        self.image_engines = self._available(IMAGE_ENGINES, installed) if "image" in types else []

    @staticmethod
    def _available(engines: str, installed: Iterable[str]) -> list[str]:
        """SearXNG silently uses its default engines in place of unknown ones, so check here."""
        wanted = [e.strip() for e in engines.split(",") if e.strip()]
        for e in wanted:
            if e not in installed:
                logger.warning("Search engine %r is not available in this SearXNG; ignoring it. "
                               "See: python scrape.py --list-engines", e)
        usable = [e for e in wanted if e in installed]
        if not usable:
            raise ValueError(f"None of these engines are available in SearXNG: {engines}")
        return usable

    def engine_report(self) -> list[str]:
        """One line per engine that was asked: how often, what it gave, what went wrong."""
        lines = []
        for engine in dict.fromkeys([*self.engines, *self.image_engines, *self._links]):
            if not self._requests[engine] and not self._links[engine]:
                continue
            line = f"{engine:20}{self._requests[engine]:4} requests{self._links[engine]:5} links"
            if self._problems[engine]:
                line += f"  problems: {', '.join(sorted(self._problems[engine]))}"
            lines.append(line)
        return lines

    def _claim(self, url: str, engine: str) -> bool:
        with self._lock:
            if url in self._seen:
                return False
            self._seen.add(url)
            self._links[engine] += 1
            return True

    def _request(self, engine: str, params: dict) -> list[dict]:
        """Ask one engine, or several at once if ``engine`` is a comma-separated list."""
        names = engine.split(",")
        with self._lock:
            now = time.monotonic()
            if now < self._resting.get(engine, 0.0):
                logger.debug("NOT SEARCHED, engine is resting | %s | %r", engine, params["q"])
                return []
            slot = max(now, self._next_slot.get(engine, 0.0))
            self._next_slot[engine] = slot + SEARCH_DELAY_SEC
            self._requests.update(names)
        time.sleep(slot - now)

        started = time.monotonic()
        try:
            resp = requests.get(SEARXNG_URL, params={**params, "engines": engine, "format": "json"},
                                timeout=SEARCH_TIMEOUT_SEC, headers={"User-Agent": USER_AGENT})
            resp.raise_for_status()
            body = resp.json()
        except requests.RequestException as exc:
            logger.error("SEARCH FAILED | %s | %r | %s | details: %s",
                         engine, params["q"], explain_error(exc), exc)
            with self._lock:
                for name in names:
                    self._problems[name].add("request failed")
            return []
        items = body.get("results", [])
        logger.debug("SEARCH | %s | %r | page %s | %d raw results | %.1fs", engine, params["q"],
                     params["pageno"], len(items), time.monotonic() - started)
        for name, reason in body.get("unresponsive_engines", []):
            with self._lock:
                self._problems[name].add(reason.removeprefix("Suspended: "))
            if name == engine and not items and any(w in reason.lower() for w in _REFUSALS):
                with self._lock:
                    now = time.monotonic()
                    first = now >= self._resting.get(engine, 0.0)
                    self._resting[engine] = now + ENGINE_REST_SEC
                if first:
                    logger.warning("Search engine %r is refusing requests (%s). Using the other "
                                   "engines and trying it again in %d seconds.",
                                   engine, reason, ENGINE_REST_SEC)
            else:
                logger.debug("Engine %s had a problem: %s", name, reason)
        return items

    def documents(self, keyword: str, type_key: str) -> list[Result]:
        ftype = FILE_TYPES[type_key]
        if _FILETYPE_OP.search(keyword):
            queries = [keyword]  # the query already says what it wants
        elif type_key == "html":
            queries = [keyword]  # a normal web search
        else:
            # json has no filetype: support anywhere, and csv only at Google, but every
            # engine indexes GitHub's file pages.
            queries = [] if type_key == "json" else [
                f"{keyword} filetype:{ext}" for ext in ftype.extensions]
            if type_key in ("json", "csv"):
                queries.append(f"{keyword} {type_key} site:github.com inurl:blob")

        out: list[Result] = []
        for engine in self.engines:
            for query in queries:
                q = _FILETYPE_OP.sub(r"mime:\1", query) if engine == "yandex" else query
                for page in range(1, MAX_PAGES + 1):
                    if len(out) >= self.max_results:
                        return out
                    items = self._request(engine, {"q": q, "pageno": page})
                    new = 0
                    for item in items:
                        url = _direct_url((item.get("url") or "").strip())
                        if not is_direct_file_url(url, ftype):
                            logger.debug("Ignored, not a direct %s link: %s", type_key, url)
                            continue
                        if len(out) >= self.max_results:
                            break
                        if not self._claim(url, item.get("engine") or engine):
                            continue
                        new += 1
                        out.append(Result(keyword, type_key, item.get("title") or "", url,
                                          item.get("content") or "", item.get("engine") or engine))
                        logger.debug("FOUND | %s | via %s | %s", type_key, out[-1].engine, url)
                    if new == 0:
                        break
        return out

    def images(self, keyword: str) -> list[Result]:
        keyword_only = _FILETYPE_OP.sub("", keyword).strip()
        out: list[Result] = []
        for page in range(1, MAX_PAGES + 1):
            items = self._request(",".join(self.image_engines), {"q": keyword_only, "pageno": page})
            new = 0
            for item in items:
                url = (item.get("img_src") or "").strip()
                if url.startswith("//"):
                    url = "https:" + url
                if not url.startswith(("http://", "https://")):
                    continue
                if len(out) >= self.max_results:
                    return out
                if not self._claim(url, item.get("engine") or "unknown"):
                    continue
                new += 1
                out.append(Result(keyword, "image", item.get("title") or "", url,
                                  item.get("content") or "", item.get("engine") or "unknown",
                                  item.get("thumbnail_src") or url, item.get("url") or ""))
                logger.debug("FOUND | image | via %s | %s", out[-1].engine, url)
            if new == 0 or len(out) >= self.max_results:
                break
        return out

    def run(self, keyword: str, type_key: str) -> list[Result]:
        started = time.monotonic()
        found = self.images(keyword) if type_key == "image" else self.documents(keyword, type_key)
        logger.info("SEARCH DONE | %s | %r | %d results%s | %.1fs", type_key, keyword, len(found),
                    via_engines(found), time.monotonic() - started)
        return found


def via_engines(results: list[Result]) -> str:
    """" via google cse 7, yandex 3", or nothing without results."""
    counts = Counter(r.engine for r in results).most_common()
    return " via " + ", ".join(f"{name} {n}" for name, n in counts) if counts else ""


def _types_for(keyword: str, types: list[str]) -> list[str]:
    """A query with its own filetype: only makes sense for that type."""
    named = {EXTENSION_TO_TYPE.get(ext.lower()) for ext in _FILETYPE_OP.findall(keyword)}
    return [t for t in types if t in named] if named else types


def search_queries(queries: Iterable[str], types: Iterable[str], max_results: int = 20,
                   engines: str = DEFAULT_ENGINES, log: Callable[[str], None] = print,
                   workers: int = SEARCH_WORKERS) -> tuple[list[Result], list[str]]:
    """Search every keyword for every file type in parallel and pool the results.

    Returns (results, skipped_messages): keywords refused by the guard are skipped, not
    fatal. A URL is only returned once, even if several keywords find it. ``log`` gets
    progress messages and is always called from the calling thread.
    """
    types = list(types)
    for t in types:
        if t not in FILE_TYPES:
            raise ValueError(f"Unknown type {t!r}. Choose from: {', '.join(FILE_TYPES)}")

    tasks: list[tuple[str, str]] = []
    skipped: list[str] = []
    for q in (q.strip() for q in queries):
        if not q:
            continue
        reason = check_query(q)
        todo = _types_for(q, types)
        if not reason and not todo:
            reason = "Its filetype: is not one of the selected file types."
        if reason:
            skipped.append(f"{q!r}: {reason}")
            logger.warning("SKIPPED KEYWORD | %r | %s", q, reason)
            continue
        tasks += [(q, t) for t in todo]
    if not tasks:
        return [], skipped

    searcher = _Searcher(engines, max_results, {t for _, t in tasks})
    logger.info("Running %d searches with %d workers; engines: %s; image engines: %s", len(tasks),
                workers, ", ".join(searcher.engines) or "-",
                ", ".join(searcher.image_engines) or "-")
    found: dict[tuple[str, str], list[Result]] = {}
    pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="search")
    try:
        futures = {pool.submit(searcher.run, *task): task for task in tasks}
        for i, fut in enumerate(as_completed(futures), 1):
            keyword, type_key = task = futures[fut]
            try:
                found[task] = fut.result()
            except Exception as exc:  # one broken search must not end the run
                logger.exception("SEARCH CRASHED | %s | %r", type_key, keyword)
                log(f"({i}/{len(tasks)}) {type_key:8} failed: {exc}  [{keyword}]")
                continue
            log(f"({i}/{len(tasks)}) {type_key:8} {len(found[task]):3} found{via_engines(found[task])}  [{keyword}]")
    finally:
        pool.shutdown(cancel_futures=True)
    log("Search engines used:")
    logger.info("Search engines used:")
    for line in searcher.engine_report():
        log(f"  {line}")
        logger.info("  %s", line)
    return [r for task in tasks for r in found.get(task, [])], skipped


def search(keyword: str, types: Iterable[str], max_results: int = 20,
           engines: str = DEFAULT_ENGINES, log: Callable[[str], None] = print) -> list[Result]:
    """Search one keyword; up to max_results per type. Raises if the guard refuses it."""
    keyword = keyword.strip()
    if not keyword:
        raise ValueError("Keyword is empty.")
    reason = check_query(keyword)
    if reason:
        logger.warning("BLOCKED KEYWORD | %r | %s", keyword, reason)
        raise BlockedQueryError(reason)
    return search_queries([keyword], types, max_results, engines, log)[0]
