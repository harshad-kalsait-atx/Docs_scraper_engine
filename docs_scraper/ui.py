"""Shared by the dashboard pages: the glass look, cached data and small helpers."""

from __future__ import annotations

import io
import os
import shutil
import zipfile
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import streamlit as st

from docs_scraper.core.config import DEFAULT_DOWNLOAD_DIR, DEFAULT_LOG_DIR
from docs_scraper.core.errors import SearxngUnavailableError
from docs_scraper.core.file_types import EXTENSION_TO_TYPE
from docs_scraper.core.models import DownloadRecord, Result
from docs_scraper.core.runlog import run_log
from docs_scraper.scraper import Scraper
from docs_scraper.search.searxng import SearxngServer
from docs_scraper.storage.link_book import ALL_LINKS, COLUMNS, LinkBook
from docs_scraper.storage.tables import Manifest

DOWNLOADS = Path(DEFAULT_DOWNLOAD_DIR)
LOGS = Path(DEFAULT_LOG_DIR)

# Containers whose key starts with "glass" become frosted panels.
_GLASS_CSS = """<style>
.stApp {
  background:
    radial-gradient(48rem 34rem at 8% -8%, rgba(109, 74, 255, .42), transparent 65%),
    radial-gradient(44rem 32rem at 100% 8%, rgba(24, 160, 200, .30), transparent 65%),
    radial-gradient(46rem 36rem at 55% 112%, rgba(214, 72, 150, .24), transparent 65%),
    #0E1024;
  background-attachment: fixed;
}
.stAppHeader { background: transparent; }
[class*="st-key-glass"] {
  background: linear-gradient(145deg, rgba(255, 255, 255, .09), rgba(255, 255, 255, .03));
  border: 1px solid rgba(255, 255, 255, .16);
  border-radius: 20px;
  padding: 1.25rem 1.4rem;
  backdrop-filter: blur(18px) saturate(150%);
  -webkit-backdrop-filter: blur(18px) saturate(150%);
  box-shadow: 0 12px 36px rgba(0, 0, 0, .30), inset 0 1px 0 rgba(255, 255, 255, .14);
}
section.stSidebar {
  background: rgba(20, 22, 48, .55);
  backdrop-filter: blur(20px);
  -webkit-backdrop-filter: blur(20px);
}
[class*="st-key-glass"] button:is([aria-checked="true"], [aria-pressed="true"]) {
  background: #6D4AFF !important;  /* the default is purple text on navy, which is hard to read */
}
[class*="st-key-glass"] button:is([aria-checked="true"], [aria-pressed="true"]) * {
  color: #fff !important;
}
.st-key-run_search button {
  background: linear-gradient(100deg, #6D4AFF, #2F6FDB);
  border: 0;
  box-shadow: 0 6px 22px rgba(109, 74, 255, .45);
}
</style>"""


def apply_glass_look() -> None:
    st.html(_GLASS_CSS)


def glass(name: str):
    """A frosted panel; ``name`` must be unique on the page."""
    return st.container(key=f"glass_{name}")


# ---- stored data, re-read only when the file changed

def _version(*paths: str | Path) -> tuple:
    return tuple(os.stat(p).st_mtime_ns if os.path.exists(p) else 0 for p in paths)


@st.cache_data(max_entries=4, show_spinner="Reading links...")
def _sheets(folder: str, version: tuple) -> dict[str, pd.DataFrame]:
    return {name: pd.DataFrame(rows, columns=list(COLUMNS))
            for name, rows in LinkBook(folder).sheets().items()}


def link_sheets() -> dict[str, pd.DataFrame]:
    """Every sheet of links.xlsx: "All links", then the runs, oldest first."""
    book = LinkBook(str(DOWNLOADS))
    sheets = _sheets(str(DOWNLOADS), _version(book.path, book.pending_path))
    return sheets or {ALL_LINKS: pd.DataFrame(columns=list(COLUMNS))}


@st.cache_data(max_entries=4, show_spinner=False)
def _manifest(folder: str, version: tuple) -> pd.DataFrame:
    return pd.DataFrame(Manifest(folder).rows(), columns=DownloadRecord.columns())


def manifest() -> pd.DataFrame:
    """Every download attempt, oldest first."""
    return _manifest(str(DOWNLOADS), _version(Manifest(str(DOWNLOADS)).json_path))


def saved_files() -> pd.DataFrame:
    """The files on disk, as downloads/<keyword>/<type>/<file>, newest first."""
    rows = []
    for path in DOWNLOADS.glob("*/*/*"):
        if path.is_file():
            info = path.stat()
            rows.append({"name": path.name, "keyword": path.parts[-3].replace("_", " "),
                         "type": path.parts[-2], "size": info.st_size,
                         "saved": datetime.fromtimestamp(info.st_mtime), "path": str(path)})
    files = pd.DataFrame(rows, columns=["name", "keyword", "type", "size", "saved", "path"])
    return files.sort_values("saved", ascending=False, ignore_index=True)


def zip_files(paths: list[str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in paths:
            if os.path.exists(path):
                archive.write(path, arcname=os.path.relpath(path, DOWNLOADS))
    return buffer.getvalue()


def size_text(size: float) -> str:
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


# ---- services

@st.cache_data(ttl="30s", max_entries=1, show_spinner=False)
def installed_engines() -> dict[str, list[str]]:
    """Engine names and their categories, or nothing while SearXNG is off."""
    try:
        return SearxngServer().engines(timeout=2)
    except SearxngUnavailableError:
        return {}


def docker_installed() -> bool:
    return shutil.which("docker") is not None


# ---- downloading, used by the search and the links page

def as_results(links: pd.DataFrame) -> list[Result]:
    """Turn rows of links.xlsx back into results, so that they can be downloaded."""
    known = manifest().drop_duplicates("url", keep="last").set_index("url")["type"].to_dict()

    def type_of(url: str) -> str:
        extension = os.path.splitext(urlparse(url).path)[1].lstrip(".").lower()
        return known.get(url) or EXTENSION_TO_TYPE.get(extension, "html")

    return [Result(row.query, type_of(row.url), "", row.url, engine=row.engine)
            for row in links.drop_duplicates("url").itertuples()]


def download(scraper: Scraper, results: list[Result], new_run: bool = False) -> list[DownloadRecord]:
    """Download with a progress bar.

    ``new_run`` means straight after a search: the links still have to be added to links.xlsx,
    and the search has already opened a log.
    """
    bar = st.progress(0.0, text=f"Downloading {len(results)} files. Stay on this page until it is done.")

    def show(i: int, n: int, rec: DownloadRecord) -> None:
        bar.progress(i / n, text=f"Downloading {i} of {n}. Stay on this page until it is done.")

    with nullcontext() if new_run else run_log(f"dashboard download of {len(results)} files"):
        records = (scraper.download if new_run else scraper.download_recorded)(results, show)
    bar.empty()
    return records


def warn_if_pending() -> None:
    if os.path.exists(LinkBook(str(DOWNLOADS)).pending_path):
        st.warning("Close it in Excel. The latest changes are kept and will be written by the next run.",
                   title="links.xlsx could not be updated", icon=":material/lock:")
