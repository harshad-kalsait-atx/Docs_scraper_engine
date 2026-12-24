"""One detailed log file per run, plus plain-language explanations of errors."""

from __future__ import annotations

import itertools
import logging
import os
import platform
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from typing import Iterator

import requests

from .config import DEFAULT_LOG_DIR

logger = logging.getLogger("docs_scraper")
logger.setLevel(logging.DEBUG)
logger.propagate = False
logger.addHandler(logging.NullHandler())

_HTTP_REASONS = {
    400: "The website rejected the request as malformed.",
    401: "The file is behind a login.",
    403: "The website refuses automated downloads or restricts this file.",
    404: "The file no longer exists; the search engine's link is out of date.",
    406: "The website refused the request, usually because it blocks scripts.",
    410: "The file was permanently removed by the website.",
    429: "Too many requests: the website is rate-limiting us. Try later or lower --workers.",
}


def explain_error(exc: BaseException) -> str:
    """Say in plain words what an exception means and what to do about it."""
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        code = exc.response.status_code
        if code >= 500:
            return f"HTTP {code}: The website's server is failing. Try again later."
        return f"HTTP {code}: {_HTTP_REASONS.get(code, 'The website refused the request.')}"
    # SSLError and ConnectTimeout are ConnectionErrors too, so they must come first.
    if isinstance(exc, requests.exceptions.SSLError):
        return "The website's security certificate is invalid, so the download was refused for safety."
    if isinstance(exc, requests.Timeout):
        return "The website took too long to answer. It may be slow, down or blocking us."
    if isinstance(exc, requests.exceptions.ChunkedEncodingError):
        return "The connection was cut off partway through the transfer."
    if isinstance(exc, requests.ConnectionError):
        text = str(exc)
        if "NameResolution" in text or "getaddrinfo" in text:
            return "The website's address could not be found: it is gone, or the internet/DNS is down."
        if "refused" in text.lower():
            return "Nothing is accepting connections at that address."
        return "The connection failed or was closed by the website."
    if isinstance(exc, requests.TooManyRedirects):
        return "The website redirects in a loop, often because it wants cookies or a login."
    if isinstance(exc, PermissionError):
        return "Windows denied access to the file. Is it open in another program?"
    if isinstance(exc, OSError) and not isinstance(exc, requests.RequestException):
        return "The file could not be written. Check free disk space and the output folder."
    if isinstance(exc, requests.RequestException):
        return "The request could not be made; the link is probably malformed."
    return "Unexpected error; the log file has the full traceback."


@contextmanager
def run_log(description: str, log_dir: str = DEFAULT_LOG_DIR) -> Iterator[str]:
    """Send everything logged inside the block to a new file; yields its path."""
    os.makedirs(log_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    for n in itertools.count(1):  # runs started in the same second get _2, _3, ...
        path = os.path.join(log_dir, f"run_{stamp}{f'_{n}' if n > 1 else ''}.log")
        try:
            handler = logging.FileHandler(path, mode="x", encoding="utf-8")
            break
        except FileExistsError:
            continue
    handler.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(threadName)-10s | %(message)s"))
    logger.addHandler(handler)
    started = time.monotonic()
    logger.info("RUN STARTED: %s", description)
    logger.debug("Python %s on %s; folder %s", sys.version.split()[0], platform.platform(), os.getcwd())
    try:
        yield path
    except KeyboardInterrupt:
        logger.warning("Stopped by the user (Ctrl+C).")
        raise
    except Exception:
        logger.exception("RUN CRASHED")
        raise
    finally:
        logger.info("RUN FINISHED in %.1f seconds", time.monotonic() - started)
        logger.removeHandler(handler)
        handler.close()
