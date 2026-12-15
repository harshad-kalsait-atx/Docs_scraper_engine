"""Download search results with validation, size limits and de-duplication."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Callable, Iterable
from urllib.parse import urlparse

import requests

from .config import (
    DEFAULT_DOWNLOAD_DIR,
    DOWNLOAD_TIMEOUT_SEC,
    DOWNLOAD_WORKERS,
    FILE_TYPES,
    MAX_DOWNLOAD_BYTES,
    USER_AGENT,
)
from .search import Result
from .validate import guess_extension, matches_type


@dataclass
class DownloadRecord:
    url: str
    type: str
    status: str  # saved | duplicate | invalid | too_large | error
    path: str = ""
    size: int = 0
    sha256: str = ""
    error: str = ""
    downloaded_at: str = ""


def _slug(text: str, limit: int = 60) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")[:limit] or "file"


class Downloader:
    def __init__(self, out_dir: str = DEFAULT_DOWNLOAD_DIR):
        self.out_dir = out_dir
        self._hashes: set[str] = set()
        self._lock = threading.Lock()

    def _fetch(self, url: str) -> tuple[bytes, str, str]:
        with requests.get(url, timeout=DOWNLOAD_TIMEOUT_SEC, stream=True,
                          allow_redirects=True,
                          headers={"User-Agent": USER_AGENT}) as resp:
            resp.raise_for_status()
            declared = int(resp.headers.get("Content-Length") or 0)
            if declared > MAX_DOWNLOAD_BYTES:
                raise OverflowError
            chunks, total = [], 0
            for chunk in resp.iter_content(64 * 1024):
                total += len(chunk)
                if total > MAX_DOWNLOAD_BYTES:
                    raise OverflowError
                chunks.append(chunk)
            return b"".join(chunks), resp.headers.get("Content-Type", ""), resp.url

    def download(self, result: Result) -> DownloadRecord:
        ftype = FILE_TYPES[result.type]
        rec = DownloadRecord(result.url, result.type, "error",
                             downloaded_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        try:
            data, content_type, final_url = self._fetch(result.url)
        except OverflowError:
            rec.status = "too_large"
            return rec
        except requests.RequestException as exc:
            rec.error = str(exc)[:200]
            return rec

        if not matches_type(data, content_type, ftype):
            rec.status = "invalid"
            rec.error = f"content does not look like {ftype.label} ({content_type or 'unknown type'})"
            return rec

        digest = hashlib.sha256(data).hexdigest()
        rec.sha256, rec.size = digest, len(data)
        with self._lock:
            if digest in self._hashes:
                rec.status = "duplicate"
                return rec
            self._hashes.add(digest)

        folder = os.path.join(self.out_dir, _slug(result.keyword), result.type)
        os.makedirs(folder, exist_ok=True)
        base = os.path.splitext(os.path.basename(urlparse(final_url).path))[0]
        ext = guess_extension(data, ftype, final_url)
        path = os.path.join(folder, f"{digest[:8]}_{_slug(base)}.{ext}")
        with open(path, "wb") as f:
            f.write(data)
        rec.status, rec.path = "saved", path
        return rec

    def download_many(self, results: Iterable[Result],
                      progress: Callable[[int, int, DownloadRecord], None] | None = None
                      ) -> list[DownloadRecord]:
        results = list(results)
        records: list[DownloadRecord] = []
        with ThreadPoolExecutor(max_workers=DOWNLOAD_WORKERS) as pool:
            futures = [pool.submit(self.download, r) for r in results]
            for i, fut in enumerate(as_completed(futures), 1):
                rec = fut.result()
                records.append(rec)
                if progress:
                    progress(i, len(results), rec)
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
                existing = []
        all_rows = existing + rows
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(all_rows, f, indent=2, ensure_ascii=False)
        with open(os.path.join(self.out_dir, "manifest.csv"), "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(DownloadRecord.__dataclass_fields__))
            writer.writeheader()
            writer.writerows(all_rows)
