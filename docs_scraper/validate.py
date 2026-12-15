"""Check that downloaded bytes really are the expected file type."""

from __future__ import annotations

from urllib.parse import urlparse

from .config import FILE_TYPES, FileType


def url_extension(url: str) -> str:
    path = urlparse(url).path.lower()
    return path.rsplit(".", 1)[-1] if "." in path.rsplit("/", 1)[-1] else ""


def is_direct_file_url(url: str, ftype: FileType) -> bool:
    """True if the URL is a real http(s) link whose path ends in one of the type's extensions."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    if "/go/v1/" in parsed.path:  # Brave redirect links seen in earlier runs
        return False
    return url_extension(url) in ftype.extensions


def matches_type(data: bytes, content_type: str, ftype: FileType) -> bool:
    content_type = (content_type or "").lower()
    if ftype.magic:
        if data.startswith(ftype.magic):
            if ftype.key == "image" and data.startswith(b"RIFF"):
                return data[8:12] == b"WEBP"
            return True
        return False
    # No signature (text/csv): trust content-type, and reject HTML error pages.
    if b"<html" in data[:512].lower():
        return False
    return content_type.startswith(ftype.mime_prefixes) or content_type == ""


def guess_extension(data: bytes, ftype: FileType, url: str) -> str:
    ext = url_extension(url)
    if ext in ftype.extensions:
        return ext
    sniff = {
        b"%PDF-": "pdf",
        b"\xff\xd8\xff": "jpg",
        b"\x89PNG": "png",
        b"GIF8": "gif",
    }
    for sig, e in sniff.items():
        if data.startswith(sig):
            return e
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    return ftype.extensions[0]


__all__ = ["FILE_TYPES", "is_direct_file_url", "matches_type", "guess_extension", "url_extension"]
