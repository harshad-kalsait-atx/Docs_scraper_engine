"""Manage links.xlsx."""

from __future__ import annotations

import os

import pandas as pd
import streamlit as st

from docs_scraper import ui
from docs_scraper.scraper import Scraper
from docs_scraper.storage.link_book import DOWNLOADED, LinkBook

STATUS_LABELS = {DOWNLOADED: "Downloaded", "not_downloaded": "Not downloaded"}

sheets = ui.link_sheets()
book = LinkBook(str(ui.DOWNLOADS))
ui.warn_if_pending()
if message := st.session_state.pop("links_message", None):
    st.success(message)


@st.dialog("Remove links?")
def confirm_removal(links: pd.DataFrame) -> None:
    st.write(f"This removes {len(links)} link(s) from every sheet of links.xlsx. Downloaded files stay.")
    if st.button("Remove", type="primary", icon=":material/delete:", key="confirm_remove"):
        try:
            book.remove(set(zip(links["query"], links["url"])))
        except OSError:
            st.error("links.xlsx is open in another program. Close it and try again.")
            return
        st.session_state.links_message = f"Removed {len(links)} link(s)."
        st.rerun()


with ui.glass("filters"):
    names = list(sheets)
    a, b = st.columns(2)
    sheet = a.selectbox("Run", [names[0], *reversed(names[1:])], key="links_run")
    links = sheets[sheet]
    text = b.text_input("Search in keyword or link", key="links_text", placeholder="lecture")
    a, b = st.columns(2)
    status = a.pills("Status", list(STATUS_LABELS), format_func=STATUS_LABELS.get, selection_mode="multi",
                     key="links_status")
    engines = b.multiselect("Engine", sorted(links["engine"].unique()), key="links_engines",
                            placeholder="All engines")

if text:
    links = links[links["query"].str.contains(text, case=False, regex=False)
                  | links["url"].str.contains(text, case=False, regex=False)]
if status:
    links = links[links["status"].isin(status)]
if engines:
    links = links[links["engine"].isin(engines)]
links = links.reset_index(drop=True)

with ui.glass("table"):
    st.caption(f"{len(links):,} of {len(sheets[sheet]):,} links. Select rows to retry or remove them.")
    # The key changes with the filters, so a selection never points at other rows.
    event = st.dataframe(
        links.assign(status=links["status"].map(STATUS_LABELS)), hide_index=True, height=460,
        on_select="rerun", selection_mode="multi-row", key=f"links_{hash((sheet, text, *status, '|', *engines))}",
        column_config={"query": st.column_config.TextColumn("Keyword", width="medium"), "engine": "Engine",
                       "url": st.column_config.LinkColumn("Link", width="large"), "status": "Status"},
        alt="Links with keyword, engine and download status")
    picked = links.iloc[[i for i in event.selection.rows if i < len(links)]]
    todo = picked[picked["status"] != DOWNLOADED]
    with st.container(horizontal=True):
        retry = st.button(f"Download selected ({len(todo)})", icon=":material/download:", type="primary",
                          disabled=todo.empty, key="retry_links")
        if st.button(f"Remove selected ({len(picked)})", icon=":material/delete:", disabled=picked.empty,
                     key="remove_links"):
            confirm_removal(picked)
        st.download_button("Export as CSV", links.to_csv(index=False).encode("utf-8-sig"), "links.csv",
                           "text/csv", icon=":material/table:")
        if os.path.exists(book.path):
            with open(book.path, "rb") as f:
                st.download_button("Get links.xlsx", f.read(), "links.xlsx", icon=":material/table_view:")
    if retry:
        results = ui.as_results(todo)
        records = ui.download(Scraper(str(ui.DOWNLOADS), say=lambda m: None, log=lambda m: None), results)
        good = sum(r.saved for r in records)
        st.session_state.links_message = (f"Downloaded {good} of {len(records)} files."
                                          + (" Overview shows why others failed." if good < len(records) else ""))
        st.rerun()
