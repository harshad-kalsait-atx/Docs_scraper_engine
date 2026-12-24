"""Settings used by the code: values from config.toml plus fixed internals."""

from __future__ import annotations

import os
from dataclasses import dataclass

from .settings import CONFIG_FILE, ConfigError, load_settings

_cfg = load_settings()
_search, _download = _cfg["search"], _cfg["download"]

SEARXNG_URL = os.environ.get("SEARXNG_URL") or _cfg["searxng"]["url"]
SEARXNG_AUTO_START = _cfg["searxng"]["auto_start"]
SEARXNG_AUTO_STOP = _cfg["searxng"]["auto_stop"]
SEARXNG_IMAGE = _cfg["searxng"]["image"]

DEFAULT_ENGINES = ",".join(_search["engines"])
IMAGE_ENGINES = ",".join(_search["image_engines"])
DEFAULT_MAX_RESULTS = _search["max_results"]
MAX_BATCH_QUERIES = _search["max_keywords"]
SEARCH_WORKERS = _search["workers"]
SEARCH_DELAY_SEC = _search["delay_seconds"]
SEARCH_TIMEOUT_SEC = _search["timeout_seconds"]
ENGINE_REST_SEC = 190  # leave a blocked engine alone this long (SearXNG suspends it for 180)

DOWNLOAD_BY_DEFAULT = _download["enabled"]
DEFAULT_DOWNLOAD_DIR = _download["folder"]
DOWNLOAD_WORKERS = _download["workers"]
DOWNLOADS_PER_HOST = _download["per_website"]
MAX_DOWNLOAD_BYTES = int(_download["max_file_mb"] * 1024 * 1024)
DOWNLOAD_TIMEOUT_SEC = _download["timeout_seconds"]
DOWNLOAD_RETRIES = _download["retries"]
DOWNLOAD_DEADLINE_SEC = 120  # for one whole file

DEFAULT_LOG_DIR = _cfg["logs"]["folder"]
USER_AGENT = "Mozilla/5.0 (compatible; CollegeDocsScraper/1.0; educational project)"


@dataclass(frozen=True)
class FileType:
    key: str
    label: str
    extensions: tuple[str, ...]
    magic: tuple[bytes, ...] = ()  # allowed leading bytes; empty = text, see validate.py


_ZIP = b"PK\x03\x04"  # docx/xlsx/pptx/odt/epub are all ZIP containers
_OLE = b"\xd0\xcf\x11\xe0"  # legacy doc/xls/ppt

FILE_TYPES: dict[str, FileType] = {
    t.key: t
    for t in (
        FileType("pdf", "PDF", ("pdf",), (b"%PDF-",)),
        FileType("word", "Word", ("docx", "doc", "odt", "rtf"), (_ZIP, _OLE, b"{\\rtf")),
        FileType("excel", "Excel", ("xlsx", "xls", "ods"), (_ZIP, _OLE)),
        FileType("csv", "CSV", ("csv", "tsv")),
        FileType("ppt", "PowerPoint", ("pptx", "ppt", "odp"), (_ZIP, _OLE)),
        FileType("html", "Web pages", ("html", "htm")),
        FileType("text", "Text", ("txt", "md")),
        FileType("json", "JSON", ("json",)),
        FileType("xml", "XML", ("xml",)),
        FileType("notebook", "Notebooks", ("ipynb",)),
        FileType("ebook", "E-books", ("epub",), (_ZIP,)),
        FileType("archive", "Archives", ("zip", "7z", "rar"),
                 (_ZIP, b"7z\xbc\xaf\x27\x1c", b"Rar!")),
        FileType("image", "Images", ("jpg", "jpeg", "png", "gif", "webp"),
                 (b"\xff\xd8\xff", b"\x89PNG", b"GIF8", b"RIFF")),
    )
}

# "docx" -> "word", "htm" -> "html", ...
EXTENSION_TO_TYPE = {ext: t.key for t in FILE_TYPES.values() for ext in t.extensions}


def parse_types(text: str) -> list[str]:
    """Turn "pdf,docx,excel" or "all" into type keys. Extensions are accepted too."""
    out: list[str] = []
    for name in (n.strip().lower().lstrip(".") for n in text.split(",")):
        if not name:
            continue
        if name == "all":
            return list(FILE_TYPES)
        key = name if name in FILE_TYPES else EXTENSION_TO_TYPE.get(name)
        if key is None:
            raise ValueError(f"Unknown file type {name!r}. Choose from: all, {', '.join(FILE_TYPES)}")
        if key not in out:
            out.append(key)
    if not out:
        raise ValueError("No file types given.")
    return out


try:
    DEFAULT_TYPES = parse_types(",".join(_search["types"]))
except ValueError as _exc:
    raise ConfigError(f"Mistake in {CONFIG_FILE}:\n  search.types: {_exc}") from None
