"""Download search results with validation, size limits and de-duplication."""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import os
import re
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Callable, Iterable
from urllib.parse import unquote, urlparse

import requests

from .config import (
    DEFAULT_DOWNLOAD_DIR,
    DOWNLOAD_DEADLINE_SEC,
    DOWNLOAD_RETRIES,
    DOWNLOAD_TIMEOUT_SEC,
    DOWNLOAD_WORKERS,
    DOWNLOADS_PER_HOST,
    FILE_TYPES,
    MAX_DOWNLOAD_BYTES,
    USER_AGENT,
)
from .runlog import explain_error, logger
from .search import Result
from .validate import guess_extension, matches_type

_MAX_RETRY_WAIT_SEC = 10


@dataclass
class DownloadRecord:
    url: str
    type: str
    status: str  # saved | duplicate | invalid | too_large | error
    path: str = ""
    size: int = 0
    sha256: str = ""
    error: str = ""  # technical message
    downloaded_at: str = ""
    explanation: str = ""  # the same in plain words
    engine: str = ""  # search engine that found the link


class _TooLarge(Exception):
    pass


def _slug(text: str, limit: int = 60) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_.")[:limit].rstrip("_.") or "file"


def _is_temporary(exc: requests.RequestException) -> bool:
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        return exc.response.status_code in (429, 500, 502, 503, 504)
    if isinstance(exc, requests.exceptions.SSLError):
        return False
    if isinstance(exc, requests.ConnectionError) and "NameResolution" in str(exc):
        return False
    return isinstance(exc, (requests.ConnectionError, requests.exceptions.ChunkedEncodingError))


def _retry_wait(exc: requests.RequestException, attempt: int) -> float:
    retry_after = exc.response.headers.get("Retry-After", "") if exc.response is not None else ""
    wait = int(retry_after) if retry_after.isdigit() else 2 ** attempt
    return min(wait, _MAX_RETRY_WAIT_SEC)


class Downloader:
    def __init__(self, out_dir: str = DEFAULT_DOWNLOAD_DIR, workers: int = DOWNLOAD_WORKERS):
        self.out_dir = out_dir
        self.workers = workers
        self._hashes: set[str] = set()
        self._lock = threading.Lock()
        self._hosts: dict[str, threading.Semaphore] = defaultdict(
            lambda: threading.Semaphore(DOWNLOADS_PER_HOST))

    def _fetch_once(self, url: str) -> tuple[bytes, str, str]:
        deadline = time.monotonic() + DOWNLOAD_DEADLINE_SEC
        with requests.get(url, timeout=DOWNLOAD_TIMEOUT_SEC, stream=True,
                          headers={"User-Agent": USER_AGENT}) as resp:
            resp.raise_for_status()
            declared = resp.headers.get("Content-Length", "")
            if declared.isdigit() and int(declared) > MAX_DOWNLOAD_BYTES:
                raise _TooLarge
            chunks, total = [], 0
            for chunk in resp.iter_content(64 * 1024):
                total += len(chunk)
                if total > MAX_DOWNLOAD_BYTES:
                    raise _TooLarge
                if time.monotonic() > deadline:
                    raise requests.Timeout(f"not finished after {DOWNLOAD_DEADLINE_SEC}s")
                chunks.append(chunk)
            return b"".join(chunks), resp.headers.get("Content-Type", ""), resp.url

    def _fetch(self, url: str) -> tuple[bytes, str, str]:
        with self._lock:
            host = self._hosts[urlparse(url).netloc.lower()]
        for attempt in range(DOWNLOAD_RETRIES + 1):
            try:
                with host:
                    return self._fetch_once(url)
            except requests.RequestException as exc:
                if attempt == DOWNLOAD_RETRIES or not _is_temporary(exc):
                    raise
                wait = _retry_wait(exc, attempt)
                logger.info("RETRY %d/%d in %ss | %s | %s", attempt + 1, DOWNLOAD_RETRIES, wait,
                            url, explain_error(exc))
                time.sleep(wait)
        raise AssertionError("unreachable")

    def _download(self, result: Result, rec: DownloadRecord) -> None:
        ftype = FILE_TYPES[result.type]
        data, content_type, final_url = self._fetch(result.url)
        rec.size = len(data)

        if not matches_type(data, content_type, ftype):
            rec.status = "invalid"
            rec.error = f"content does not look like {ftype.label} ({content_type or 'unknown type'})"
            rec.explanation = ("The link did not lead to a real file of this type, but probably "
                               "to a login, error or preview page.")
            return

        digest = hashlib.sha256(data).hexdigest()
        rec.sha256 = digest
        with self._lock:
            if digest in self._hashes:
                rec.status = "duplicate"
                rec.explanation = "The same file was already saved from another link in this run."
                return
            self._hashes.add(digest)

        folder = os.path.join(self.out_dir, _slug(result.keyword), result.type)
        base = os.path.splitext(os.path.basename(unquote(urlparse(final_url).path)))[0]
        ext = guess_extension(data, ftype, final_url, result.url)
        path = os.path.join(folder, f"{digest[:8]}_{_slug(base)}.{ext}")
        try:
            os.makedirs(folder, exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        except OSError:
            with self._lock:
                self._hashes.discard(digest)
            raise
        rec.status, rec.path = "saved", path

    def download(self, result: Result) -> DownloadRecord:
        rec = DownloadRecord(result.url, result.type, "error",
                             downloaded_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                             engine=result.engine)
        started = time.monotonic()
        logger.debug("DOWNLOAD START | %s | %s", result.type, result.url)
        try:
            self._download(result, rec)
        except _TooLarge:
            rec.status = "too_large"
            rec.explanation = f"The file is over the {MAX_DOWNLOAD_BYTES // 2**20} MB limit."
        except Exception as exc:  # one bad link must not end the run
            rec.error = str(exc)[:300] or type(exc).__name__
            rec.explanation = explain_error(exc)
            logger.debug("Traceback for %s", result.url, exc_info=True)

        took = time.monotonic() - started
        if rec.status == "saved":
            logger.info("SAVED | %s | %d bytes | %.1fs | %s | via %s | from %s",
                        rec.type, rec.size, took, rec.path, rec.engine, rec.url)
        elif rec.status == "duplicate":
            logger.info("DUPLICATE | %s | %s | %s", rec.type, rec.url, rec.explanation)
        else:
            logger.log(logging.ERROR if rec.status == "error" else logging.WARNING,
                       "%s | %s | %.1fs | %s | via %s | why: %s | details: %s",
                       rec.status.upper(), rec.type, took, rec.url, rec.engine, rec.explanation, rec.error or "-")
        return rec

    def download_many(self, results: Iterable[Result],
                      progress: Callable[[int, int, DownloadRecord], None] | None = None
                      ) -> list[DownloadRecord]:
        """Download in parallel. ``progress`` is always called from the calling thread."""
        results = list(results)
        records: list[DownloadRecord] = []
        logger.info("Downloading %d files with %d workers", len(results), self.workers)
        pool = ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix="download")
        try:
            futures = [pool.submit(self.download, r) for r in results]
            for i, fut in enumerate(as_completed(futures), 1):
                rec = fut.result()
                records.append(rec)
                if progress:
                    progress(i, len(results), rec)
        finally:  # also after Ctrl+C, so files already saved are still listed
            pool.shutdown(cancel_futures=True)
            self.write_manifest(records)
        return records

    def write_manifest(self, records: list[DownloadRecord]) -> None:
        os.makedirs(self.out_dir, exist_ok=True)
        rows = [asdict(r) for r in records]
        json_path = os.path.join(self.out_dir, "manifest.json")
        existing: list[dict] = []
        if os.path.exists(json_path):
            try:
                with open(json_path, encoding="utf-8") as f:
                    existing = json.load(f)
            except (OSError, json.JSONDecodeError):
                logger.warning("Could not read %s; starting a new one.", json_path)
        all_rows = existing + rows
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(all_rows, f, indent=2, ensure_ascii=False)
        with open(os.path.join(self.out_dir, "manifest.csv"), "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(DownloadRecord.__dataclass_fields__))
            writer.writeheader()
            writer.writerows(all_rows)
