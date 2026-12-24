"""Check that downloaded bytes really are the expected file type."""

from __future__ import annotations

import json
from urllib.parse import urlparse

from .config import EXTENSION_TO_TYPE, FileType


def url_extension(url: str) -> str:
    path = urlparse(url).path.lower()
    return path.rsplit(".", 1)[-1] if "." in path.rsplit("/", 1)[-1] else ""


def is_direct_file_url(url: str, ftype: FileType) -> bool:
    """True if the URL is a real http(s) link to the given type of file.

    Most types need a matching extension. Web pages usually have none, so for html
    anything that is not a link to another known file type is accepted.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    if "/go/v1/" in parsed.path:  # Brave redirect links seen in earlier runs
        return False
    ext = url_extension(url)
    if ftype.key == "html":
        return EXTENSION_TO_TYPE.get(ext, "html") == "html"
    return ext in ftype.extensions


def _looks_like_html(data: bytes) -> bool:
    head = data[:4096].lower()
    return b"<html" in head or b"<!doctype html" in head


def matches_type(data: bytes, content_type: str, ftype: FileType) -> bool:
    if ftype.magic:
        if ftype.key == "image" and data.startswith(b"RIFF"):
            return data[8:12] == b"WEBP"
        return data.startswith(ftype.magic)

    # Text formats have no signature, so look at the content. Servers label them too
    # inconsistently (CSV as octet-stream, ...) for the content type to be decisive.
    utf16 = data.startswith((b"\xff\xfe", b"\xfe\xff"))
    if not data.strip() or (b"\0" in data[:4096] and not utf16):
        return False
    if ftype.key == "html":
        return _looks_like_html(data) or (
            "html" in (content_type or "").lower() and data.lstrip()[:1] == b"<")
    if _looks_like_html(data):  # an error or login page instead of the file
        return False
    if ftype.key in ("json", "notebook"):
        try:
            parsed = json.loads(data)
        except (ValueError, RecursionError):
            return False
        if ftype.key == "json":
            return True
        # Current notebooks have "cells"; format 3 and older have "worksheets".
        return isinstance(parsed, dict) and ("cells" in parsed or "worksheets" in parsed)
    if ftype.key == "xml":
        return utf16 or data.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<")
    return True


def guess_extension(data: bytes, ftype: FileType, *urls: str) -> str:
    """Pick the file extension from the first URL that has a fitting one, else the content."""
    for url in urls:
        ext = url_extension(url)
        if ext in ftype.extensions:
            return ext
    sniff = {
        b"\xff\xd8\xff": "jpg",
        b"\x89PNG": "png",
        b"GIF8": "gif",
        b"RIFF": "webp",
    }
    for sig, e in sniff.items():
        if e in ftype.extensions and data.startswith(sig):
            return e
    return ftype.extensions[0]
