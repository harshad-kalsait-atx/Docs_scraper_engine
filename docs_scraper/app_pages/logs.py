"""Read the log of each run."""

from __future__ import annotations

from datetime import datetime

import streamlit as st

from docs_scraper import ui

MAX_LINES = 1000
paths = sorted(ui.LOGS.glob("run_*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
if not paths:
    st.info("Each search and download writes a log, which you can read here.", title="No logs yet")
    st.stop()


def label(path) -> str:
    return f"{datetime.fromtimestamp(path.stat().st_mtime):%d %b %Y, %H:%M:%S}  ({path.stem})"


with ui.glass("log"):
    a, b = st.columns(2, vertical_alignment="bottom")
    path = a.selectbox("Run", paths, format_func=label, key="log_run")
    level = b.segmented_control("Show", ["Problems", "Main steps", "Everything"], default="Main steps",
                                required=True, key="log_level")
    text = path.read_text(encoding="utf-8", errors="replace")
    hidden = {"Problems": ("DEBUG", "INFO"), "Main steps": ("DEBUG",), "Everything": ()}[level]

    lines, keep = [], True
    for line in text.splitlines():
        parts = line.split(" | ", 3)
        if len(parts) == 4:  # otherwise the line continues the one before it
            keep = parts[1].strip() not in hidden
        if keep:
            lines.append(line)
    if len(lines) > MAX_LINES:
        st.caption(f"Showing the last {MAX_LINES} of {len(lines):,} lines. Download the log for all of them.")
    if lines:
        st.code("\n".join(lines[-MAX_LINES:]), language=None, height=520)
    else:
        st.caption("No problems in this run.")
    st.download_button("Download this log", text, path.name, "text/plain", icon=":material/download:")
