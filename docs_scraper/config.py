"""Central settings for the scraper."""

from __future__ import annotations

import os
from dataclasses import dataclass

SEARXNG_URL = os.environ.get("SEARXNG_URL", "http://localhost:8080/search")
DEFAULT_ENGINES = "google,duckduckgo,brave,bing"
IMAGE_ENGINES = "bing images,duckduckgo images,google images"

SEARCH_DELAY_SEC = 2.5  # pause between SearXNG requests so engines don't throttle us
SEARCH_TIMEOUT_SEC = 20
DOWNLOAD_TIMEOUT_SEC = 25
MAX_DOWNLOAD_BYTES = 25 * 1024 * 1024  # 25 MB per file
DOWNLOAD_WORKERS = 4
DEFAULT_DOWNLOAD_DIR = "downloads"
USER_AGENT = "Mozilla/5.0 (compatible; CollegeDocsScraper/1.0; educational project)"


@dataclass(frozen=True)
class FileType:
    key: str
    label: str
    extensions: tuple[str, ...]
    mime_prefixes: tuple[str, ...]
    magic: tuple[bytes, ...]  # allowed leading bytes; empty = no signature check


FILE_TYPES: dict[str, FileType] = {
    "pdf": FileType(
        "pdf", "PDF", ("pdf",), ("application/pdf",), (b"%PDF-",)
    ),
    "image": FileType(
        "image",
        "Images",
        ("jpg", "jpeg", "png", "gif", "webp"),
        ("image/",),
        (b"\xff\xd8\xff", b"\x89PNG", b"GIF8", b"RIFF"),
    ),
    "word": FileType(
        "word",
        "Word",
        ("docx", "doc"),
        (
            "application/msword",
            "application/vnd.openxmlformats-officedocument.wordprocessingml",
        ),
        (b"PK\x03\x04", b"\xd0\xcf\x11\xe0"),
    ),
    "ppt": FileType(
        "ppt",
        "PowerPoint",
        ("pptx", "ppt"),
        (
            "application/vnd.ms-powerpoint",
            "application/vnd.openxmlformats-officedocument.presentationml",
        ),
        (b"PK\x03\x04", b"\xd0\xcf\x11\xe0"),
    ),
    "excel": FileType(
        "excel",
        "Excel",
        ("xlsx", "xls"),
        (
            "application/vnd.ms-excel",
            "application/vnd.openxmlformats-officedocument.spreadsheetml",
        ),
        (b"PK\x03\x04", b"\xd0\xcf\x11\xe0"),
    ),
    "text": FileType(
        "text", "Text / CSV", ("txt", "csv"), ("text/",), ()
    ),
    "archive": FileType(
        "archive",
        "ZIP",
        ("zip",),
        ("application/zip", "application/x-zip"),
        (b"PK\x03\x04",),
    ),
}
