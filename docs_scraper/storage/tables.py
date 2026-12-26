"""Tables that are kept both as JSON and as CSV."""

from __future__ import annotations

import csv
import json
import os
from typing import Iterable

from ..core.models import DownloadRecord, Record, Result
from ..core.runlog import logger


class RecordTable:
    """Base class: writes records to <name>.json and <name>.csv in one folder."""

    name: str
    record_type: type[Record]

    def __init__(self, folder: str):
        self.folder = folder
        self.json_path = os.path.join(folder, f"{self.name}.json")
        self.csv_path = os.path.join(folder, f"{self.name}.csv")

    def _write(self, rows: list[dict]) -> None:
        os.makedirs(self.folder, exist_ok=True)
        with open(self.json_path, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=2, ensure_ascii=False)
        with open(self.csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=self.record_type.columns())
            writer.writeheader()
            writer.writerows(rows)


class ResultsTable(RecordTable):
    """What the last run found."""

    name = "results"
    record_type = Result

    def replace(self, results: Iterable[Result]) -> None:
        self._write([r.to_dict() for r in results])


class Manifest(RecordTable):
    """Every download ever tried."""

    name = "manifest"
    record_type = DownloadRecord

    def append(self, records: Iterable[DownloadRecord]) -> None:
        self._write(self._existing() + [r.to_dict() for r in records])

    def _existing(self) -> list[dict]:
        if os.path.exists(self.json_path):
            try:
                with open(self.json_path, encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, json.JSONDecodeError):
                logger.warning("Could not read %s; starting a new one.", self.json_path)
        return []
