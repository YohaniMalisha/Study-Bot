"""Streamlit entry point: `uv run streamlit run src/study_bot/ui/app.py`.

Runs on every page load, so shared pieces (page config, navigation, sidebar) live here.
"""

from pathlib import Path

import streamlit as st

from study_bot.ui.layout import sidebar_usage

PAGES_DIR = Path(__file__).parent / "pages"

st.set_page_config(page_title="Study Bot", page_icon="📚", layout="centered")

navigation = st.navigation(
    [
        st.Page(PAGES_DIR / "1_Chat.py", title="Chat", icon="💬", default=True),
    ]
)
navigation.run()
sidebar_usage()
