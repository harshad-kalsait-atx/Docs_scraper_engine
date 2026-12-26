"""One whole run: start SearXNG, search, download, and record everything that was found."""

from __future__ import annotations

from contextlib import nullcontext
from typing import Callable

from .core.config import DEFAULT_DOWNLOAD_DIR, DEFAULT_ENGINES, DOWNLOAD_WORKERS, IMAGE_ENGINES, MAX_DOWNLOAD_BYTES
from .core.models import DownloadRecord, Result
from .download.downloader import Downloader
from .search.guard import check_query
from .search.searcher import Searcher
from .search.searxng import SearxngServer
from .storage.link_book import LinkBook
from .storage.tables import ResultsTable


class Scraper:
    """Puts the parts together, for the command line and the dashboard.

    ``say`` gets the messages about starting and stopping SearXNG, ``log`` the search progress.
    """

    def __init__(self, out_dir: str = DEFAULT_DOWNLOAD_DIR, engines: str = DEFAULT_ENGINES,
                 download_workers: int = DOWNLOAD_WORKERS, say: Callable[[str], None] = print,
                 log: Callable[[str], None] = print, image_engines: str = IMAGE_ENGINES,
                 max_file_bytes: int = MAX_DOWNLOAD_BYTES):
        self.say = say
        self.log = log
        self.searcher = Searcher(engines, log=lambda m: log(f"  {m}"), image_engines=image_engines)
        self.downloader = Downloader(out_dir, download_workers, max_file_bytes)
        self.results_table = ResultsTable(out_dir)
        self.link_book = LinkBook(out_dir)
        self.links_file = self.results_table.csv_path  # where the user finds this run's links

    def search(self, keywords: list[str], types: list[str], max_results: int,
               per_engine: bool = False) -> tuple[list[Result], list[str]]:
        """Returns the results and a message for each keyword that was skipped."""
        # No need to start anything when every keyword is going to be refused.
        allowed = any(check_query(k) is None for k in keywords)
        with SearxngServer(self.say) if allowed else nullcontext():
            self.log("\nSearching...")
            results, skipped = self.searcher.search_many(keywords, types, max_results, per_engine)
        self.results_table.replace(results)
        return results, skipped

    def download(self, results: list[Result],
                 progress: Callable[[int, int, DownloadRecord], None]) -> list[DownloadRecord]:
        """Download the results and record them as a new run."""
        downloaded: set[str] = set()
        try:
            return self._download(results, progress, downloaded)
        finally:  # also after Ctrl+C
            self.record_links(results, downloaded)

    def download_recorded(self, results: list[Result],
                          progress: Callable[[int, int, DownloadRecord], None]) -> list[DownloadRecord]:
        """Download links that are in links.xlsx already, and update their status there."""
        downloaded: set[str] = set()
        try:
            return self._download(results, progress, downloaded)
        finally:
            if downloaded:
                self.links_file = self.link_book.mark_downloaded(downloaded)

    def record_links(self, results: list[Result], downloaded: set[str] = frozenset()) -> None:
        if results:
            self.links_file = self.link_book.record_run(results, downloaded)

    def _download(self, results: list[Result], progress: Callable[[int, int, DownloadRecord], None],
                  downloaded: set[str]) -> list[DownloadRecord]:
        def track(i: int, n: int, rec: DownloadRecord) -> None:
            if rec.saved:
                downloaded.add(rec.url)
            progress(i, n, rec)

        return self.downloader.download_many(results, track)
