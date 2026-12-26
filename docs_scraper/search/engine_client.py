"""Talks to the search engines through SearXNG without overloading them."""

from __future__ import annotations

import threading
import time
from collections import Counter, defaultdict
from typing import Iterable

import requests

from ..core.config import ENGINE_REST_SEC, SEARCH_DELAY_SEC, SEARCH_TIMEOUT_SEC, SEARXNG_URL, USER_AGENT
from ..core.runlog import explain_error, logger
from .searxng import SearxngServer

# SearXNG's words for "this engine is refusing us"; asking again only makes it worse.
_REFUSALS = ("captcha", "too many requests", "access denied", "suspended")


class EngineClient:
    """State shared by the search threads of one run.

    Spaces out the requests to each engine, rests engines that refuse us, hands out every
    URL only once and counts what each engine contributed.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._installed = SearxngServer().engines()
        self._seen: set[str] = set()
        self._next_slot: dict[str, float] = {}
        self._resting: dict[str, float] = {}  # blocked engine -> when to try it again

        self._requests: Counter[str] = Counter()  # per engine
        self._links: Counter[str] = Counter()
        self._raw_results: Counter[str] = Counter()
        self._problems: dict[str, set[str]] = defaultdict(set)

    def available(self, engines: str) -> list[str]:
        """SearXNG silently uses its default engines in place of unknown ones, so check here."""
        wanted = [e.strip() for e in engines.split(",") if e.strip()]
        for e in wanted:
            if e not in self._installed:
                logger.warning("Search engine %r is not available in this SearXNG; ignoring it. "
                               "See: python scrape.py --list-engines", e)
        usable = [e for e in wanted if e in self._installed]
        if not usable:
            raise ValueError(f"None of these engines are available in SearXNG: {engines}")
        return usable

    def claim(self, url: str, engine: str) -> bool:
        """True the first time a URL is seen; later finds of the same URL are dropped."""
        with self._lock:
            if url in self._seen:
                return False
            self._seen.add(url)
            self._links[engine] += 1
            return True

    def request(self, engine: str, query: str, page: int) -> list[dict]:
        """Ask one engine, or several at once if ``engine`` is a comma-separated list."""
        names = engine.split(",")
        with self._lock:
            now = time.monotonic()
            if now < self._resting.get(engine, 0.0):
                logger.debug("NOT SEARCHED, engine is resting | %s | %r", engine, query)
                return []
            slot = max(now, self._next_slot.get(engine, 0.0))
            self._next_slot[engine] = slot + SEARCH_DELAY_SEC
            self._requests.update(names)
        time.sleep(slot - now)

        started = time.monotonic()
        try:
            resp = requests.get(SEARXNG_URL, params={"q": query, "pageno": page, "engines": engine,
                                                     "format": "json"},
                                timeout=SEARCH_TIMEOUT_SEC, headers={"User-Agent": USER_AGENT})
            resp.raise_for_status()
            body = resp.json()
        except requests.RequestException as exc:
            logger.error("SEARCH FAILED | %s | %r | %s | details: %s",
                         engine, query, explain_error(exc), exc)
            with self._lock:
                for name in names:
                    self._problems[name].add("request failed")
            return []
        items = body.get("results", [])
        with self._lock:
            self._raw_results.update(item.get("engine") or engine for item in items)
        logger.debug("SEARCH | %s | %r | page %s | %d raw results | %.1fs", engine, query,
                     page, len(items), time.monotonic() - started)
        for name, reason in body.get("unresponsive_engines", []):
            self._note_problem(engine, name, reason, got_results=bool(items))
        return items

    def _note_problem(self, asked: str, name: str, reason: str, got_results: bool) -> None:
        with self._lock:
            self._problems[name].add(reason.removeprefix("Suspended: "))
        if name != asked or got_results or not any(w in reason.lower() for w in _REFUSALS):
            logger.debug("Engine %s had a problem: %s", name, reason)
            return
        with self._lock:
            now = time.monotonic()
            first = now >= self._resting.get(asked, 0.0)
            self._resting[asked] = now + ENGINE_REST_SEC
        if first:
            logger.warning("Search engine %r is refusing requests (%s). Using the other "
                           "engines and trying it again in %d seconds.", asked, reason, ENGINE_REST_SEC)

    def report(self, engines: Iterable[str]) -> list[str]:
        """One line per engine that was asked: how often, what it gave, what went wrong."""
        lines = []
        for engine in dict.fromkeys([*engines, *self._links]):
            if not self._requests[engine] and not self._links[engine]:
                continue
            line = f"{engine:20}{self._requests[engine]:4} requests{self._links[engine]:5} links"
            if self._problems[engine]:
                line += f"  problems: {', '.join(sorted(self._problems[engine]))}"
            if self._raw_results[engine] and not self._links[engine]:
                line += f"  {self._raw_results[engine]} results, but no new links to files of this type"
            lines.append(line)
        return lines
