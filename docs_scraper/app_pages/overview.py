"""Totals over all runs."""

from __future__ import annotations

import streamlit as st

from docs_scraper import ui
from docs_scraper.storage.link_book import ALL_LINKS, DOWNLOADED, NOT_DOWNLOADED

sheets = ui.link_sheets()
links = sheets[ALL_LINKS]
files = ui.saved_files()
ui.warn_if_pending()

if links.empty:
    st.info("Run a search first, and its numbers will show up here.", title="No links yet")
    st.stop()

downloaded = int((links["status"] == DOWNLOADED).sum())
with ui.glass("totals"):
    with st.grid(5, min_column_width=120):
        st.metric("Runs", len(sheets) - 1)
        st.metric("Links found", f"{len(links):,}")
        st.metric("Downloaded", f"{downloaded:,}")
        st.metric("Success rate", f"{downloaded / len(links):.0%}")
        st.metric("Files on disk", ui.size_text(files["size"].sum()), help=f"{len(files)} files")

left, right = st.columns(2)
with left, ui.glass("engines"):
    st.subheader("Links by engine", anchor=False)
    by_engine = links.assign(engine=links["engine"].replace("", "unknown")).pivot_table(
        index="engine", columns="status", values="url", aggfunc="count", fill_value=0)
    by_engine = by_engine.reindex(columns=[DOWNLOADED, NOT_DOWNLOADED], fill_value=0)
    by_engine = by_engine.loc[by_engine.sum(axis=1).sort_values().index].tail(12).reset_index()
    st.echarts_chart({
        "legend": {"top": 0}, "tooltip": {"trigger": "axis"}, "dataset": {"source": by_engine},
        "xAxis": {"type": "value", "minInterval": 1}, "yAxis": {"type": "category"},
        "series": [{"type": "bar", "stack": "links", "name": label, "encode": {"x": column, "y": "engine"}}
                   for column, label in ((DOWNLOADED, "Downloaded"), (NOT_DOWNLOADED, "Not downloaded"))],
    }, height=340, key="engine_chart", alt=f"Links per engine, most from {by_engine['engine'].iloc[-1]}")

with right, ui.glass("reasons"):
    st.subheader("Why downloads fail", anchor=False)
    attempts = ui.manifest()
    failed = attempts[attempts["status"] != "saved"]
    if failed.empty:
        st.caption("No failed downloads so far.")
    else:
        reasons = failed["explanation"].replace("", "Unknown").value_counts().head(8)
        st.dataframe(
            reasons.rename_axis("reason").reset_index(name="count")[["count", "reason"]], hide_index=True, height=340,
            column_config={"reason": st.column_config.TextColumn("Reason", width="large"),
                           "count": st.column_config.ProgressColumn("Files", format="%d", min_value=0, width="small",
                                                                    max_value=int(reasons.max()))},
            alt="Most common reasons why files were not saved")

with ui.glass("runs"):
    st.subheader("Latest runs", anchor=False)
    runs = [{"run": name, "links": len(rows), "downloaded": (rows["status"] == DOWNLOADED).mean()}
            for name, rows in reversed(sheets.items()) if name != ALL_LINKS]
    st.dataframe(runs[:15], hide_index=True, alt="Latest runs with their share of downloaded links", column_config={
        "run": st.column_config.TextColumn("Run", width="large"), "links": "Links",
        "downloaded": st.column_config.ProgressColumn("Downloaded", format="percent", min_value=0, max_value=1)})
