"""The data passed between searching, downloading and storing."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields


class Record:
    """Base for the dataclasses that end up as rows in a file."""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def columns(cls) -> list[str]:
        return [f.name for f in fields(cls)]


@dataclass
class Result(Record):
    """One link found by a search."""

    keyword: str
    type: str
    title: str
    url: str
    snippet: str = ""
    engine: str = ""
    thumbnail: str = ""
    source_page: str = ""


@dataclass
class DownloadRecord(Record):
    """What happened when one link was downloaded."""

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

    @property
    def saved(self) -> bool:
        return self.status == "saved"
