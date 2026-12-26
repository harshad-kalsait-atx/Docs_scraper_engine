"""Set up a search, look through the results and download them."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from docs_scraper import ui
from docs_scraper.core.config import load_settings, parse_types, save_settings
from docs_scraper.core.errors import ConfigError, SearxngUnavailableError
from docs_scraper.core.file_types import FILE_TYPES
from docs_scraper.core.runlog import run_log
from docs_scraper.scraper import Scraper
from docs_scraper.search.query_loader import dedupe, load_queries_bytes

POPULAR = ["google cse", "yandex", "duckduckgo", "brave", "bing"]  # best at finding files first
POPULAR_IMAGES = ["bing images", "google images", "brave.images", "duckduckgo images", "wikicommons.images"]
TOTAL, EACH = "In total", "From each engine"
MAX_COUNT = 500

state = st.session_state


def reset_options() -> None:
    """Fill the form with the values from config.toml."""
    settings = load_settings()
    search, downloads = settings["search"], settings["download"]
    state.types = parse_types(",".join(search["types"]))
    state.count = min(search["max_results"], MAX_COUNT)
    state.count_mode = EACH if search["per_engine"] else TOTAL
    state.engines = search["engines"]
    state.image_engines = search["image_engines"]
    state.max_mb = max(1, round(downloads["max_file_mb"]))
    state.workers = min(downloads["workers"], 32)
    state.max_keywords = search["max_keywords"]
    state.auto_download = downloads["enabled"]


def save_defaults() -> None:
    search = {"max_results": state.count, "per_engine": state.count_mode == EACH,
              "max_keywords": state.max_keywords}
    # An empty choice can't be a default, so the old one stays.
    if state.types:
        search["types"] = "all" if len(state.types) == len(FILE_TYPES) else state.types
    for key in ("engines", "image_engines"):
        if state.get(key):
            search[key] = state[key]
    try:
        save_settings({"search": search, "download": {
            "enabled": state.auto_download, "max_file_mb": state.max_mb, "workers": state.workers}})
        state.notice = "Saved. The command line uses these defaults now too."
    except (ConfigError, OSError) as exc:
        state.save_error = str(exc)


def set_types(types: list[str]) -> None:
    state.types = types


def engine_options(popular: list[str], category: str, chosen: list[str]) -> list[str]:
    """Popular engines first, then everything else SearXNG offers."""
    installed = ui.installed_engines()
    offered = [e for e in popular if not installed or e in installed]
    others = sorted(e for e, categories in installed.items() if category in categories)
    return list(dict.fromkeys([*offered, *chosen, *others]))


if "types" not in state:
    reset_options()
state.setdefault("results", [])
state.setdefault("records", {})
state.setdefault("skipped", [])
state.setdefault("report", [])

keep = {"persist_state": "session"}

with ui.glass("form"):
    source = st.segmented_control("Keywords from", ["Type them", "Upload a list"], default="Type them",
                                  required=True, key="source", **keep)
    keywords: list[str] = []
    if source == "Type them":
        text = st.text_area("Keywords, one per line", key="keywords", height=100,
                            placeholder="machine learning lecture notes\ndata structures notes", **keep)
        keywords = dedupe(text.splitlines())
    else:
        upload = st.file_uploader("Keyword file", type=["txt", "json", "csv"],
                                  help="One keyword per line, a JSON list, or a CSV with a query column.")
        if upload is not None:
            try:
                keywords = load_queries_bytes(upload.getvalue(), upload.name)
                st.caption(f"{len(keywords)} keywords found in {upload.name}.")
            except ValueError as exc:
                st.error(str(exc), title="That file could not be read")

    st.pills("File types", list(FILE_TYPES), format_func=lambda k: FILE_TYPES[k].label,
             selection_mode="multi", key="types", **keep)
    with st.container(horizontal=True):
        st.button("Select all", type="tertiary", on_click=set_types, args=(list(FILE_TYPES),))
        st.button("Clear", type="tertiary", on_click=set_types, args=([],))

    left, right = st.columns(2)
    count = left.number_input("Links per file type", 1, MAX_COUNT, key="count", **keep)
    mode = right.segmented_control(
        "Count them", [TOTAL, EACH], required=True, key="count_mode", **keep,
        help="In total: the engines are asked in order until there are enough links. "
             "From each engine: that many links from every engine you pick.")

    documents = [t for t in state.types if t != "image"]
    if documents:
        st.multiselect("Search engines", engine_options(POPULAR, "general", state.engines), key="engines",
                       help="Asked in this order. google cse is Google; the engine named google often gives "
                            "links that can't be used.", **keep)
    if "image" in state.types:
        st.multiselect("Image search engines", engine_options(POPULAR_IMAGES, "images", state.image_engines),
                       key="image_engines", **keep)

    with st.expander("More options", icon=":material/tune:"):
        a, b = st.columns(2)
        site = a.text_input("Only from this website", placeholder="mit.edu", key="site", **keep)
        exclude = b.text_input("Leave out these words", placeholder="exam syllabus", key="exclude", **keep)
        a, b, c = st.columns(3)
        a.number_input("Largest file (MB)", 1, 2000, key="max_mb", **keep)
        b.number_input("Parallel downloads", 1, 32, key="workers", **keep)
        c.number_input("Most keywords in one run", 1, 1000, key="max_keywords", **keep)

    st.toggle("Download right after searching", key="auto_download", **keep)

    if len(keywords) > state.max_keywords:
        st.warning(f"Only the first {state.max_keywords} of {len(keywords)} keywords will run. "
                   "You can raise the limit under More options.")
        keywords = keywords[:state.max_keywords]
    missing = ("a keyword" if not keywords else "a file type" if not state.types else
               "a search engine" if documents and not state.engines else
               "an image search engine" if "image" in state.types and not state.image_engines else "")
    if missing:
        st.caption(f"Add {missing} to start.")
    else:
        each = mode == EACH
        most = len(keywords) * count * (
            len(documents) * (len(state.engines) if each else 1)
            + ("image" in state.types) * (len(state.image_engines) if each else 1))
        st.caption(f"Up to **{most:,}** links. Engines often have fewer, and some block frequent searches.")

    with st.container(horizontal=True, vertical_alignment="center"):
        start = st.button("Search", icon=":material/search:", type="primary", key="run_search",
                          disabled=bool(missing))
        st.button("Save as my defaults", icon=":material/save:", on_click=save_defaults, key="save_defaults")
        st.button("Reset", icon=":material/restart_alt:", type="tertiary", on_click=reset_options, key="reset")

if notice := state.pop("notice", None):
    st.success(notice)
if error := state.pop("save_error", None):
    st.error(error, title="The defaults were not saved")


def new_scraper(log=lambda message: None) -> Scraper:
    return Scraper(str(ui.DOWNLOADS), ",".join(state.engines), state.workers, say=log, log=log,
                   image_engines=",".join(state.image_engines), max_file_bytes=state.max_mb * 1024 * 1024)


if start:
    extra = "".join(f" -{word}" for word in exclude.split())
    if site.strip():
        extra += f" site:{site.strip()}"
    state.results, state.records, state.skipped, state.report = [], {}, [], []
    with st.status("Searching...", expanded=True) as status:
        try:
            scraper = new_scraper(st.text)
            with run_log(f"dashboard search: {len(keywords)} keyword(s)"):
                state.results, state.skipped = scraper.search(
                    [k + extra for k in keywords], state.types, count, mode == EACH)
                state.report = scraper.searcher.engine_report
                if state.auto_download and state.results:
                    status.update(label=f"Found {len(state.results)} links, downloading...")
                    state.records = {r.url: r for r in ui.download(scraper, state.results, new_run=True)}
                else:
                    scraper.record_links(state.results)
            status.update(label=f"Finished: {len(state.results)} links found", state="complete", expanded=False)
        except (SearxngUnavailableError, ValueError, OSError) as exc:
            status.update(label="The search stopped", state="error")
            st.error(str(exc))

for message in state.skipped:
    st.warning(message, title="Keyword skipped", icon=":material/block:")
if state.report:
    with st.expander("How each engine answered", icon=":material/dns:", expanded=len(state.report) > 1):
        st.code("\n".join(state.report), language=None)
ui.warn_if_pending()

results, records = state.results, state.records
if not results:
    if start:
        st.info("Try broader keywords or other engines.",
                title="Nothing found")
    st.stop()

table = pd.DataFrame([r.to_dict() for r in results])
table["status"] = [records[u].status.replace("_", " ") if u in records else "not downloaded" for u in table["url"]]
table["reason"] = [records[u].explanation if u in records else "" for u in table["url"]]
saved = [r.path for r in records.values() if r.saved]

with ui.glass("results"):
    st.subheader("Results", anchor=False)
    with st.container(horizontal=True):
        st.metric("Links found", len(table))
        st.metric("Downloaded", len(saved))
        for engine, found in table["engine"].value_counts().head(5).items():
            st.metric(f"From {engine}", int(found))

    present = [t for t in FILE_TYPES if t in set(table["type"])]
    if len(present) > 1:
        shown = st.pills("Show", present, format_func=lambda k: FILE_TYPES[k].label, selection_mode="multi",
                         key="shown_types")
        if shown:
            table = table[table["type"].isin(shown)].reset_index(drop=True)

    event = st.dataframe(
        table[["status", "title", "type", "engine", "keyword", "url", "reason"]],
        column_config={
            "status": "Status", "type": "Type", "engine": "Engine", "keyword": "Keyword",
            "title": st.column_config.TextColumn("Title", width="large"),
            "url": st.column_config.LinkColumn("Link"),
            "reason": st.column_config.TextColumn("Why it was not saved", width="large"),
        },
        hide_index=True, on_select="rerun", selection_mode="multi-row", key="results_table",
        alt="Links found by this search with their download status")

    picked = table.iloc[[i for i in event.selection.rows if i < len(table)]]
    chosen = set(picked["url"]) or set(table["url"])
    todo = [r for r in results if r.url in chosen and not (r.url in records and records[r.url].saved)]
    with st.container(horizontal=True):
        fetch = st.button(f"Download {'selected' if len(picked) else 'all remaining'} ({len(todo)})",
                          icon=":material/download:", type="primary", disabled=not todo, key="download")
        st.download_button("Export this list", table.to_csv(index=False).encode("utf-8-sig"), "results.csv",
                           "text/csv", icon=":material/table:")
        if saved:
            st.download_button("Save files as ZIP", lambda: ui.zip_files(saved), "docscout_files.zip",
                               "application/zip", icon=":material/folder_zip:")
    st.caption("Select rows to download only those.")
    if fetch:
        state.records |= {r.url: r for r in ui.download(new_scraper(), todo)}
        st.rerun()

images = table[table["type"] == "image"].head(20)
if len(images):
    with st.expander("Image preview", icon=":material/image:", on_change="rerun", key="preview") as preview:
        if preview.open:
            with st.grid(5):
                for row in images.itertuples():
                    st.image(row.thumbnail or row.url, caption=(row.title or "Untitled")[:50],
                             alt=row.title or "Untitled search result")
