"""Streamlit front end.  Run with:  streamlit run docs_scraper/app.py"""

from __future__ import annotations

import io
import os
import sys
import zipfile

import pandas as pd
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from docs_scraper.config import DEFAULT_DOWNLOAD_DIR, FILE_TYPES  # noqa: E402
from docs_scraper.downloader import Downloader  # noqa: E402
from docs_scraper.query_loader import MAX_BATCH_QUERIES, load_queries_text  # noqa: E402
from docs_scraper.search import BlockedQueryError, Result, search, search_queries  # noqa: E402

st.set_page_config(page_title="Docs scraper", page_icon=":material/travel_explore:", layout="wide")

if "results" not in st.session_state:
    st.session_state.results = []
    st.session_state.records = []
    st.session_state.keyword = ""

st.title(":material/travel_explore: Docs scraper")
st.caption("Search the web for PDFs, images, Office documents and more, using a local SearXNG instance.")

mode = st.segmented_control(
    "Search mode",
    options=["keyword", "query_file"],
    format_func=lambda m: {"keyword": "Single keyword", "query_file": "Query file (from query_forge)"}[m],
    default="keyword",
    label_visibility="collapsed",
)

with st.form("search_form"):
    batch_queries: list[str] = []
    keyword = ""
    if mode == "query_file":
        st.caption(
            "Upload a JSON or CSV file produced by `query_forge.py --json queries.json` "
            f"(or `--csv`). At most {MAX_BATCH_QUERIES} queries are run per batch."
        )
        upload = st.file_uploader("Query file", type=["json", "csv"])
        if upload is not None:
            try:
                batch_queries = load_queries_text(upload.getvalue().decode("utf-8"), upload.name)
            except Exception as exc:
                st.error(f"Could not read that file: {exc}", title="Invalid query file")
        if batch_queries:
            shown = batch_queries[:MAX_BATCH_QUERIES]
            st.success(f"Loaded {len(batch_queries)} queries; the first {len(shown)} will run.")
            st.dataframe({"query": shown}, hide_index=True,
                         alt="Queries that will be searched")
    else:
        keyword = st.text_input("Keyword", placeholder="e.g. machine learning lecture notes")

    types = st.pills(
        "File types",
        options=list(FILE_TYPES),
        format_func=lambda k: FILE_TYPES[k].label,
        selection_mode="multi",
        default=["pdf", "image"],
    )
    max_results = st.slider("Max results per type", 5, 50, 15)
    submitted = st.form_submit_button("Search", icon=":material/search:", type="primary")

if submitted:
    if mode == "query_file" and not batch_queries:
        st.warning("Upload a query file first.")
    elif mode == "keyword" and not keyword.strip():
        st.warning("Enter a keyword first.")
    elif not types:
        st.warning("Pick at least one file type.")
    else:
        with st.status("Searching...", expanded=False) as status:
            try:
                if mode == "query_file":
                    capped = batch_queries[:MAX_BATCH_QUERIES]
                    results, skipped = search_queries(capped, types, max_results, log=st.write)
                    st.session_state.results = results
                    st.session_state.keyword = f"{len(capped)} generated queries"
                    for msg in skipped:
                        st.write(f":material/block: {msg}")
                else:
                    st.session_state.results = search(keyword, types, max_results, log=st.write)
                    st.session_state.keyword = keyword
                st.session_state.records = []
                status.update(label=f"Found {len(st.session_state.results)} results", state="complete")
            except BlockedQueryError as exc:
                status.update(label="Query blocked", state="error")
                st.error(str(exc), title="Blocked query")
            except Exception as exc:  # connection refused, bad JSON, etc.
                status.update(label="Search failed", state="error")
                st.error(f"{exc}\n\nIs SearXNG running at localhost:8080?", title="Search failed")

results: list[Result] = st.session_state.results
if results:
    df = pd.DataFrame([r.to_dict() for r in results])
    st.subheader(f"Results for “{st.session_state.keyword}”")
    present = [t for t in FILE_TYPES if t in set(df["type"])]
    tabs = st.tabs([f"{FILE_TYPES[t].label} ({(df['type'] == t).sum()})" for t in present])

    selected_urls: set[str] = set()
    for tab, t in zip(tabs, present):
        with tab:
            sub = df[df["type"] == t].reset_index(drop=True)
            if t == "image":
                cols = st.columns(5)
                for i, row in sub.iterrows():
                    with cols[i % 5]:
                        st.image(row["thumbnail"] or row["url"], alt=row["title"] or "Search result image")
                        st.caption(f"[{(row['title'] or 'image')[:40]}]({row['url']})")
            event = st.dataframe(
                sub[["title", "url", "engine", "snippet"]],
                column_config={
                    "title": st.column_config.TextColumn("Title", pinned=True),
                    "url": st.column_config.LinkColumn("File link"),
                    "engine": st.column_config.TextColumn("Engine"),
                    "snippet": st.column_config.TextColumn("Snippet"),
                },
                hide_index=True,
                on_select="rerun",
                selection_mode="multi-row",
                key=f"table_{t}",
                alt=f"{FILE_TYPES[t].label} results; select rows to download",
            )
            selected_urls.update(sub.iloc[event.selection.rows]["url"])

    st.caption("Select rows in the tables to download only those files, or download everything.")
    with st.container(horizontal=True):
        dl_selected = st.button(f"Download selected ({len(selected_urls)})", icon=":material/download:",
                                disabled=not selected_urls)
        dl_all = st.button(f"Download all ({len(results)})", icon=":material/download_for_offline:")
        st.download_button("Export results CSV", df.to_csv(index=False), "results.csv", "text/csv",
                           icon=":material/table:")

    if dl_selected or dl_all:
        targets = [r for r in results if dl_all or r.url in selected_urls]
        bar = st.progress(0.0, text="Downloading...")

        def on_progress(i: int, n: int, rec) -> None:
            bar.progress(i / n, text=f"Downloading {i}/{n}")

        st.session_state.records = Downloader(DEFAULT_DOWNLOAD_DIR).download_many(targets, on_progress)
        bar.empty()

    records = st.session_state.records
    if records:
        rec_df = pd.DataFrame([r.__dict__ for r in records])
        saved = rec_df[rec_df["status"] == "saved"]
        st.success(f"Saved {len(saved)} of {len(rec_df)} files to `{os.path.abspath(DEFAULT_DOWNLOAD_DIR)}`.")
        st.dataframe(
            rec_df[["status", "type", "size", "path", "url", "error"]],
            column_config={
                "size": st.column_config.NumberColumn("Size", format="compact"),
                "url": st.column_config.LinkColumn("Source"),
            },
            hide_index=True,
            alt="Download outcome for each file",
        )
        if len(saved):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for p in saved["path"]:
                    zf.write(p, arcname=os.path.relpath(p, DEFAULT_DOWNLOAD_DIR))
            st.download_button("Download ZIP of saved files", buf.getvalue(), "scraped_files.zip",
                               "application/zip", icon=":material/folder_zip:", type="primary")
