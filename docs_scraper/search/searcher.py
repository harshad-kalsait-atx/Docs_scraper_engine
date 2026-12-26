"""Search many keywords and file types in parallel."""

from __future__ import annotations

import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Iterable

from ..core.config import DEFAULT_ENGINES, IMAGE_ENGINES, SEARCH_WORKERS
from ..core.errors import BlockedQueryError
from ..core.file_types import FILE_TYPES
from ..core.models import Result
from ..core.runlog import logger
from .engine_client import EngineClient
from .guard import check_query
from .strategies import DocumentSearch, ImageSearch, SearchStrategy, types_for


def _via_engines(results: list[Result]) -> str:
    """" via google cse 7, yandex 3", or nothing without results."""
    counts = Counter(r.engine for r in results).most_common()
    return " via " + ", ".join(f"{name} {n}" for name, n in counts) if counts else ""


class Searcher:
    """Turns keywords into links. ``log`` gets progress messages, always from the calling thread."""

    def __init__(self, engines: str = DEFAULT_ENGINES, workers: int = SEARCH_WORKERS,
                 log: Callable[[str], None] = print):
        self.engines = engines
        self.workers = workers
        self.log = log

    def search_many(self, keywords: Iterable[str], types: Iterable[str],
                    max_results: int = 20) -> tuple[list[Result], list[str]]:
        """Search every keyword for every file type and pool the results.

        Returns (results, skipped_messages): keywords refused by the guard are skipped, not
        fatal. A URL is only returned once, even if several keywords find it.
        """
        tasks, skipped = self._plan(keywords, list(types))
        if not tasks:
            return [], skipped

        client = EngineClient()
        wanted = {t for _, t in tasks}
        documents = DocumentSearch(client, self.engines, max_results) if wanted - {"image"} else None
        images = ImageSearch(client, IMAGE_ENGINES, max_results) if "image" in wanted else None
        document_engines = documents.engines if documents else []
        image_engines = images.engines if images else []
        logger.info("Running %d searches with %d workers; engines: %s; image engines: %s", len(tasks),
                    self.workers, ", ".join(document_engines) or "-", ", ".join(image_engines) or "-")

        found = self._run_all(tasks, lambda type_key: images if type_key == "image" else documents)

        self.log("Search engines used:")
        logger.info("Search engines used:")
        for line in client.report([*document_engines, *image_engines]):
            self.log(f"  {line}")
            logger.info("  %s", line)
        return [r for task in tasks for r in found.get(task, [])], skipped

    def search_one(self, keyword: str, types: Iterable[str], max_results: int = 20) -> list[Result]:
        """Search one keyword; up to max_results per type. Raises if the guard refuses it."""
        keyword = keyword.strip()
        if not keyword:
            raise ValueError("Keyword is empty.")
        reason = check_query(keyword)
        if reason:
            logger.warning("BLOCKED KEYWORD | %r | %s", keyword, reason)
            raise BlockedQueryError(reason)
        return self.search_many([keyword], types, max_results)[0]

    @staticmethod
    def _plan(keywords: Iterable[str], types: list[str]) -> tuple[list[tuple[str, str]], list[str]]:
        """The (keyword, type) searches to run, and why other keywords are left out."""
        for t in types:
            if t not in FILE_TYPES:
                raise ValueError(f"Unknown type {t!r}. Choose from: {', '.join(FILE_TYPES)}")
        tasks: list[tuple[str, str]] = []
        skipped: list[str] = []
        for keyword in (k.strip() for k in keywords):
            if not keyword:
                continue
            reason = check_query(keyword)
            todo = types_for(keyword, types)
            if not reason and not todo:
                reason = "Its filetype: is not one of the selected file types."
            if reason:
                skipped.append(f"{keyword!r}: {reason}")
                logger.warning("SKIPPED KEYWORD | %r | %s", keyword, reason)
                continue
            tasks += [(keyword, t) for t in todo]
        return tasks, skipped

    def _run_all(self, tasks: list[tuple[str, str]], strategy_for: Callable[[str], SearchStrategy]
                 ) -> dict[tuple[str, str], list[Result]]:
        found: dict[tuple[str, str], list[Result]] = {}
        pool = ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix="search")
        try:
            futures = {pool.submit(self._run_one, strategy_for(task[1]), *task): task for task in tasks}
            for i, fut in enumerate(as_completed(futures), 1):
                keyword, type_key = task = futures[fut]
                try:
                    found[task] = fut.result()
                except Exception as exc:  # one broken search must not end the run
                    logger.exception("SEARCH CRASHED | %s | %r", type_key, keyword)
                    self.log(f"({i}/{len(tasks)}) {type_key:8} failed: {exc}  [{keyword}]")
                    continue
                self.log(f"({i}/{len(tasks)}) {type_key:8} {len(found[task]):3} found"
                         f"{_via_engines(found[task])}  [{keyword}]")
        finally:
            pool.shutdown(cancel_futures=True)
        return found

    @staticmethod
    def _run_one(strategy: SearchStrategy, keyword: str, type_key: str) -> list[Result]:
        started = time.monotonic()
        found = strategy.find(keyword, type_key)
        logger.info("SEARCH DONE | %s | %r | %d results%s | %.1fs", type_key, keyword, len(found),
                    _via_engines(found), time.monotonic() - started)
        return found
