"""How to search for one kind of file: documents and images need different queries."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod

from ..core.file_types import EXTENSION_TO_TYPE, FILE_TYPES
from ..core.models import Result
from ..core.runlog import logger
from .engine_client import EngineClient

_FILETYPE_OP = re.compile(r"\bfiletype:\s*\.?(\w+)", re.IGNORECASE)


def types_for(keyword: str, types: list[str]) -> list[str]:
    """A query with its own filetype: only makes sense for that type."""
    named = {EXTENSION_TO_TYPE.get(ext.lower()) for ext in _FILETYPE_OP.findall(keyword)}
    return [t for t in types if t in named] if named else types


class SearchStrategy(ABC):
    """Base class: which engines to use, and how to turn a keyword into results."""

    def __init__(self, client: EngineClient, engines: str, max_results: int, per_engine: bool = False):
        self.client = client
        self.engines = client.available(engines)
        self.max_results = max_results
        self.per_engine = per_engine
        self.max_pages = max(5, max_results // 10 + 2)  # engines give about 10 links a page

    def find(self, keyword: str, type_key: str) -> list[Result]:
        """Links for one keyword and file type: up to max_results, or that many from each engine."""
        if not self.per_engine:
            return self._collect(keyword, type_key, self.engines)
        return [r for engine in self.engines for r in self._collect(keyword, type_key, [engine])]

    @abstractmethod
    def _collect(self, keyword: str, type_key: str, engines: list[str]) -> list[Result]:
        """Up to max_results links from these engines together."""


class DocumentSearch(SearchStrategy):
    """Asks the engines one after the other until there are enough links."""

    def _collect(self, keyword: str, type_key: str, engines: list[str]) -> list[Result]:
        out: list[Result] = []
        for engine in engines:
            for query in self._queries(keyword, type_key):
                q = _FILETYPE_OP.sub(r"mime:\1", query) if engine == "yandex" else query
                for page in range(1, self.max_pages + 1):
                    if len(out) >= self.max_results:
                        return out
                    if not self._add_page(out, keyword, type_key, engine, q, page):
                        break
        return out

    @staticmethod
    def _queries(keyword: str, type_key: str) -> list[str]:
        if _FILETYPE_OP.search(keyword):
            return [keyword]  # the query already says what it wants
        if type_key == "html":
            return [keyword]  # a normal web search
        # json has no filetype: support anywhere, and csv only at Google, but every
        # engine indexes GitHub's file pages.
        queries = [] if type_key == "json" else [
            f"{keyword} filetype:{ext}" for ext in FILE_TYPES[type_key].extensions]
        if type_key in ("json", "csv"):
            queries.append(f"{keyword} {type_key} site:github.com inurl:blob")
        return queries

    @staticmethod
    def _direct_url(url: str) -> str:
        """GitHub's /blob/ links show a web page around the file; /raw/ is the file itself."""
        return re.sub(r"^(https?://github\.com/[^/]+/[^/]+)/blob/", r"\1/raw/", url)

    def _add_page(self, out: list[Result], keyword: str, type_key: str, engine: str,
                  query: str, page: int) -> int:
        """Append the new links of one result page to ``out``; returns how many there were."""
        new = 0
        for item in self.client.request(engine, query, page):
            url = self._direct_url((item.get("url") or "").strip())
            found_by = item.get("engine") or engine
            if not FILE_TYPES[type_key].accepts_url(url):
                logger.debug("Ignored, not a direct %s link: %s", type_key, url)
                continue
            if len(out) >= self.max_results:
                break
            if not self.client.claim(url, found_by):
                continue
            new += 1
            out.append(Result(keyword, type_key, item.get("title") or "", url,
                              item.get("content") or "", found_by))
            logger.debug("FOUND | %s | via %s | %s", type_key, found_by, url)
        return new


class ImageSearch(SearchStrategy):
    """Asks all image engines at once."""

    def _collect(self, keyword: str, type_key: str, engines: list[str]) -> list[Result]:
        keyword_only = _FILETYPE_OP.sub("", keyword).strip()
        out: list[Result] = []
        for page in range(1, self.max_pages + 1):
            new = 0
            for item in self.client.request(",".join(engines), keyword_only, page):
                url = (item.get("img_src") or "").strip()
                found_by = item.get("engine") or "unknown"
                if url.startswith("//"):
                    url = "https:" + url
                if not url.startswith(("http://", "https://")):
                    continue
                if len(out) >= self.max_results:
                    return out
                if not self.client.claim(url, found_by):
                    continue
                new += 1
                out.append(Result(keyword, "image", item.get("title") or "", url,
                                  item.get("content") or "", found_by,
                                  item.get("thumbnail_src") or url, item.get("url") or ""))
                logger.debug("FOUND | image | via %s | %s", found_by, url)
            if new == 0 or len(out) >= self.max_results:
                break
        return out
