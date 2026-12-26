"""links.xlsx: every link ever found, with one sheet per run and an "All links" sheet."""

from __future__ import annotations

import json
import os
import re
import zipfile
from datetime import datetime
from typing import Iterable

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.worksheet import Worksheet

from ..core.models import Result
from ..core.runlog import logger

COLUMNS = ("query", "engine", "url", "status")
DOWNLOADED, NOT_DOWNLOADED = "downloaded", "not_downloaded"
ALL_LINKS = "All links"
_WIDTHS = {"A": 40, "B": 16, "C": 100, "D": 18}
_MAX_SHEET_NAME = 31  # Excel's limit


def _put(ws: Worksheet, row: int, values: Iterable[str]) -> None:
    for col, value in enumerate(values, 1):
        cell = ws.cell(row, col, ILLEGAL_CHARACTERS_RE.sub("", value))
        cell.data_type = "s"  # web text starting with "=" must not become a formula


def _new_sheet(wb: Workbook, name: str, index: int | None = None) -> Worksheet:
    ws = wb.create_sheet(name, index)
    _put(ws, 1, COLUMNS)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for letter, width in _WIDTHS.items():
        ws.column_dimensions[letter].width = width
    ws.freeze_panes = "A2"
    return ws


def _sheet_name(wb: Workbook, stamp: str, rows: list[list[str]]) -> str:
    """"20261224_163000 machine lear", unique and without characters Excel refuses."""
    query = re.sub(r"[^\w .-]+", " ", rows[0][0]).strip()
    base = f"{stamp} {query}"[:_MAX_SHEET_NAME].strip()
    name, n = base, 2
    taken = {s.lower() for s in wb.sheetnames}
    while name.lower() in taken:
        suffix = f"_{n}"
        name, n = base[:_MAX_SHEET_NAME - len(suffix)] + suffix, n + 1
    return name


def _add_run(wb: Workbook, stamp: str, rows: list[list[str]]) -> str:
    ws = _new_sheet(wb, _sheet_name(wb, stamp, rows))
    for i, row in enumerate(rows, 2):
        _put(ws, i, row)
    ws.auto_filter.ref = ws.dimensions

    # One row per query and link; once downloaded, a link stays "downloaded".
    everything = wb[ALL_LINKS] if ALL_LINKS in wb.sheetnames else _new_sheet(wb, ALL_LINKS, 0)
    where = {(q, url): i for i, (q, _, url, _) in enumerate(
        everything.iter_rows(min_row=2, max_col=len(COLUMNS), values_only=True), 2)}
    next_row = everything.max_row + 1
    for row in rows:
        key = tuple(ILLEGAL_CHARACTERS_RE.sub("", v) for v in (row[0], row[2]))
        if key not in where:
            where[key] = next_row
            _put(everything, next_row, row)
            next_row += 1
        elif row[3] == DOWNLOADED:
            _put(everything, where[key], row)
    everything.auto_filter.ref = everything.dimensions
    return ws.title


def _mark_downloaded(wb: Workbook, urls: set[str]) -> None:
    """Update "All links" and, for each link, the newest run that found it."""
    status = COLUMNS.index("status") + 1
    waiting = set(urls)
    for ws in reversed(wb.worksheets):  # newest first, "All links" is the first sheet
        look_for = urls if ws.title == ALL_LINKS else waiting
        hits = [(row, url) for row, (url,) in enumerate(
            ws.iter_rows(min_row=2, min_col=3, max_col=3, values_only=True), 2) if url in look_for]
        for row, url in hits:
            ws.cell(row, status, DOWNLOADED)
        waiting -= {url for _, url in hits}


def _remove(wb: Workbook, links: set[tuple[str, str]]) -> None:
    """Delete (query, url) rows everywhere, and runs that have no links left."""
    for ws in list(wb.worksheets):
        rows = list(ws.iter_rows(min_row=2, max_col=len(COLUMNS), values_only=True))
        keep = [r for r in rows if (r[0], r[2]) not in links]
        if len(keep) == len(rows):
            continue
        if not keep and ws.title != ALL_LINKS:
            wb.remove(ws)
            continue
        ws.delete_rows(2, len(rows))
        for i, row in enumerate(keep, 2):
            _put(ws, i, [v or "" for v in row])
        ws.auto_filter.ref = ws.dimensions


class LinkBook:
    """links.xlsx in one folder.

    If the workbook can't be updated (usually because it is open in Excel), the change waits
    in links_pending.json and is made by the next run, so nothing is lost.
    """

    def __init__(self, folder: str):
        self.folder = folder
        self.path = os.path.join(folder, "links.xlsx")
        self.pending_path = os.path.join(folder, "links_pending.json")

    def record_run(self, results: list[Result], downloaded: set[str]) -> str:
        """Add one run; ``downloaded`` has the URLs that were saved. Returns where it went."""
        return self._update({
            "stamp": datetime.now().strftime("%Y%m%d_%H%M%S"),
            "rows": [[r.keyword, r.engine, r.url, DOWNLOADED if r.url in downloaded else NOT_DOWNLOADED]
                     for r in results],
        })

    def mark_downloaded(self, urls: set[str]) -> str:
        """Links from an earlier run have been downloaded after all. Returns where that was noted."""
        return self._update({"downloaded": sorted(urls)})

    def remove(self, links: set[tuple[str, str]]) -> None:
        """Delete links, given as (query, url). Raises OSError if the workbook is locked."""
        wb = self._open()
        for change in self._pending():
            self._apply(wb, change)
        _remove(wb, links)
        self._save(wb)

    def sheets(self) -> dict[str, list[tuple[str, str, str, str]]]:
        """The rows of every sheet, "All links" first, including changes that are still waiting."""
        wb = self._open()
        for change in self._pending():
            self._apply(wb, change)
        return {ws.title: [tuple(v or "" for v in row) for row in
                           ws.iter_rows(min_row=2, max_col=len(COLUMNS), values_only=True)]
                for ws in wb.worksheets}

    def _update(self, change: dict) -> str:
        os.makedirs(self.folder, exist_ok=True)
        changes = [*self._pending(), change]
        try:
            wb = self._open()
            for c in changes:
                sheet = self._apply(wb, c)
            self._save(wb)
        except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, InvalidFileException) as exc:
            logger.debug("Could not update %s", self.path, exc_info=True)
            with open(self.pending_path, "w", encoding="utf-8") as f:
                json.dump(changes, f, indent=2, ensure_ascii=False)
            logger.warning("Could not update %s (%s). If it is open in Excel, close it: this run's links are "
                           "kept in %s and will be added by the next run.", self.path, exc, self.pending_path)
            return self.pending_path
        logger.info("LINKS | %d links written to %s, sheet %r",
                    len(change.get("rows") or change["downloaded"]), self.path, sheet)
        return f"{self.path}  (sheet '{sheet}')"

    @staticmethod
    def _apply(wb: Workbook, change: dict) -> str:
        """Make one change in the open workbook; returns the name of the sheet it is about."""
        if "rows" in change:
            return _add_run(wb, change["stamp"], change["rows"])
        _mark_downloaded(wb, set(change["downloaded"]))
        return ALL_LINKS

    def _pending(self) -> list[dict]:
        if not os.path.exists(self.pending_path):
            return []
        with open(self.pending_path, encoding="utf-8") as f:
            return json.load(f)

    def _open(self) -> Workbook:
        if os.path.exists(self.path):
            return load_workbook(self.path)
        wb = Workbook()
        wb.remove(wb.active)
        return wb

    def _save(self, wb: Workbook) -> None:
        temp = self.path + ".tmp"
        try:
            wb.save(temp)
            os.replace(temp, self.path)  # never leaves a half-written workbook
        finally:
            if os.path.exists(temp):
                os.remove(temp)
        if os.path.exists(self.pending_path):
            os.remove(self.pending_path)
