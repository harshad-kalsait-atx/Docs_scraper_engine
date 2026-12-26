"""Manage the downloaded files."""

from __future__ import annotations

import os

import streamlit as st

from docs_scraper import ui

files = ui.saved_files()
if message := st.session_state.pop("files_message", None):
    st.success(message)
if files.empty:
    st.info("Files you download will show up here.", title="No files yet")
    st.stop()


@st.dialog("Delete files?")
def confirm_deletion(paths: list[str]) -> None:
    st.write(f"This permanently deletes {len(paths)} file(s) from your computer. Their links stay in links.xlsx.")
    if st.button("Delete", type="primary", icon=":material/delete:", key="confirm_delete"):
        deleted = 0
        for path in paths:
            try:
                os.remove(path)
                deleted += 1
            except OSError as exc:
                st.error(f"{os.path.basename(path)}: {exc.strerror}. Is it open in another program?")
        if deleted == len(paths):
            st.session_state.files_message = f"Deleted {deleted} file(s)."
            st.rerun()


with ui.glass("filters"):
    a, b, c = st.columns(3)
    text = a.text_input("Search by name", key="files_text", placeholder="lecture")
    keywords = b.multiselect("Keyword", sorted(files["keyword"].unique()), key="files_keywords",
                             placeholder="All keywords")
    types = c.multiselect("Type", sorted(files["type"].unique()), key="files_types", placeholder="All types")

if text:
    files = files[files["name"].str.contains(text, case=False, regex=False)]
if keywords:
    files = files[files["keyword"].isin(keywords)]
if types:
    files = files[files["type"].isin(types)]
files = files.reset_index(drop=True)

with ui.glass("table"):
    st.caption(f"{len(files):,} files, {ui.size_text(files['size'].sum())}. Select rows to save or delete them.")
    event = st.dataframe(
        files, hide_index=True, height=460, on_select="rerun", selection_mode="multi-row",
        key=f"files_{hash((text, *keywords, '|', *types, len(files)))}",
        column_config={"name": st.column_config.TextColumn("Name", width="large"), "keyword": "Keyword",
                       "type": "Type", "size": st.column_config.NumberColumn("Size", format="bytes"),
                       "saved": st.column_config.DatetimeColumn("Saved", format="D MMM YYYY, HH:mm"),
                       "path": "Location"},
        alt="Downloaded files with keyword, type and size")
    picked = files.iloc[[i for i in event.selection.rows if i < len(files)]]["path"].tolist()
    with st.container(horizontal=True):
        st.download_button(f"Save selected as ZIP ({len(picked)})", lambda: ui.zip_files(picked),
                           "docscout_files.zip", "application/zip", icon=":material/folder_zip:", type="primary",
                           disabled=not picked)
        if st.button(f"Delete selected ({len(picked)})", icon=":material/delete:", disabled=not picked,
                     key="delete_files"):
            confirm_deletion(picked)
