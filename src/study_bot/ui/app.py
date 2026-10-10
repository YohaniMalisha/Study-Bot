"""Streamlit entry point: `uv run streamlit run src/study_bot/ui/app.py`.

Runs on every page load, so shared pieces (page config, style, navigation, sidebar) live here.
"""

from pathlib import Path

import streamlit as st

from study_bot.ui.auth import require_password
from study_bot.ui.layout import inject_style, sidebar_usage

PAGES_DIR = Path(__file__).parent / "pages"

st.set_page_config(
    page_title="Study Bot",
    page_icon="📚",
    layout="centered",
    initial_sidebar_state="auto",  # open on desktop, collapsed on phones
)
inject_style()
require_password()  # no-op unless APP_PASSWORD is set
st.sidebar.markdown("### 📚 Study Bot")

navigation = st.navigation(
    [
        st.Page(PAGES_DIR / "1_Chat.py", title="Chat", icon="💬", default=True),
        st.Page(PAGES_DIR / "2_Files.py", title="Files", icon="📁"),
    ]
)
navigation.run()
sidebar_usage()
