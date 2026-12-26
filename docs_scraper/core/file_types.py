"""The file types the scraper knows, and how to recognise each one."""

from __future__ import annotations

import json
from dataclasses import dataclass
from urllib.parse import urlparse


def _url_extension(url: str) -> str:
    path = urlparse(url).path.lower()
    return path.rsplit(".", 1)[-1] if "." in path.rsplit("/", 1)[-1] else ""


def _looks_like_html(data: bytes) -> bool:
    head = data[:4096].lower()
    return b"<html" in head or b"<!doctype html" in head


@dataclass(frozen=True)
class FileType:
    key: str
    label: str
    extensions: tuple[str, ...]
    magic: tuple[bytes, ...] = ()  # allowed leading bytes; empty = text, see matches()

    def accepts_url(self, url: str) -> bool:
        """True if the URL is a real http(s) link to this type of file.

        Most types need a matching extension. Web pages usually have none, so for html
        anything that is not a link to another known file type is accepted.
        """
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return False
        if "/go/v1/" in parsed.path:  # Brave redirect links seen in earlier runs
            return False
        ext = _url_extension(url)
        if self.key == "html":
            return EXTENSION_TO_TYPE.get(ext, "html") == "html"
        return ext in self.extensions

    def matches(self, data: bytes, content_type: str) -> bool:
        """True if downloaded bytes really are this type of file."""
        if self.magic:
            if self.key == "image" and data.startswith(b"RIFF"):
                return data[8:12] == b"WEBP"
            return data.startswith(self.magic)

        # Text formats have no signature, so look at the content. Servers label them too
        # inconsistently (CSV as octet-stream, ...) for the content type to be decisive.
        utf16 = data.startswith((b"\xff\xfe", b"\xfe\xff"))
        if not data.strip() or (b"\0" in data[:4096] and not utf16):
            return False
        if self.key == "html":
            return _looks_like_html(data) or (
                "html" in (content_type or "").lower() and data.lstrip()[:1] == b"<")
        if _looks_like_html(data):  # an error or login page instead of the file
            return False
        if self.key in ("json", "notebook"):
            try:
                parsed = json.loads(data)
            except (ValueError, RecursionError):
                return False
            if self.key == "json":
                return True
            # Current notebooks have "cells"; format 3 and older have "worksheets".
            return isinstance(parsed, dict) and ("cells" in parsed or "worksheets" in parsed)
        if self.key == "xml":
            return utf16 or data.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<")
        return True

    def pick_extension(self, data: bytes, *urls: str) -> str:
        """The extension of the first URL that has a fitting one, else judged by the content."""
        for url in urls:
            ext = _url_extension(url)
            if ext in self.extensions:
                return ext
        for signature, ext in _IMAGE_SIGNATURES.items():
            if ext in self.extensions and data.startswith(signature):
                return ext
        return self.extensions[0]


_IMAGE_SIGNATURES = {b"\xff\xd8\xff": "jpg", b"\x89PNG": "png", b"GIF8": "gif", b"RIFF": "webp"}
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
