"""The dashboard.  Run with:  streamlit run docs_scraper/app.py"""

from __future__ import annotations

import os
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from docs_scraper import ui  # noqa: E402

st.set_page_config(layout="wide")
ui.apply_glass_look()
assets = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
st.logo(os.path.join(assets, "logo.svg"), size="large", icon_image=os.path.join(assets, "icon.svg"))

page = st.navigation([
    st.Page("app_pages/new_search.py", title="New search", icon=":material/travel_explore:", default=True,
            help="Choose keywords, file types, engines and counts, then search and download."),
    st.Page("app_pages/overview.py", title="Overview", icon=":material/monitoring:",
            help="Totals, how each engine performs and why downloads fail."),
    st.Page("app_pages/links.py", title="Links", icon=":material/link:",
            help="Every link found so far. Filter, retry, remove or export them."),
    st.Page("app_pages/files.py", title="Files", icon=":material/folder_open:",
            help="The downloaded files. Save them as a ZIP or delete them."),
    st.Page("app_pages/logs.py", title="Logs", icon=":material/receipt_long:",
            help="What happened in each run, step by step."),
])

with st.sidebar:
    if ui.installed_engines():
        st.badge("Search engine running", icon=":material/check_circle:", color="green")
    elif ui.docker_installed():
        st.badge("Search engine starts when needed", icon=":material/schedule:", color="blue")
    else:
        st.badge("Docker not found", icon=":material/error:", color="red")

st.title(page.title, icon=page.icon, anchor=False)
page.run()
