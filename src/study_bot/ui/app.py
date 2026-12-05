"""Streamlit entry point: `uv run streamlit run src/study_bot/ui/app.py`.

Runs on every page load, so shared pieces (page config, style, navigation, sidebar) live here.
"""

import logging
import threading
import traceback
from pathlib import Path

import streamlit as st
from PIL import Image

from study_bot.ui.auth import groq_setup_page, login_page, logout_button, needs_auth, needs_groq_key
from study_bot.ui.layout import get_container, inject_style

log = logging.getLogger(__name__)
PAGES_DIR = Path(__file__).parent / "pages"


def _warm_up() -> None:
    """Pre-load heavy imports in a background thread at server start."""
    try:
        import chromadb  # noqa: F401
        import sentence_transformers  # noqa: F401

        c = get_container()
        _ = c.embedder   # load sentence-transformer weights into memory
    except Exception:
        pass  # warm-up is best-effort; errors must never crash the server


threading.Thread(target=_warm_up, daemon=True, name="sb-warmup").start()

_LOGO_PATH = Path(__file__).parent.parent.parent.parent / ".streamlit" / "static" / "logo.webp"
_page_icon = Image.open(_LOGO_PATH) if _LOGO_PATH.exists() else "🦉"

st.set_page_config(
    page_title="Study Hunter",
    page_icon=_page_icon,
    layout="wide",
    initial_sidebar_state="auto",  # open on desktop, collapsed on phones
)
inject_style()

if _LOGO_PATH.exists():
    st.logo(str(_LOGO_PATH), size="large")

if needs_auth():
    st.navigation(
        [st.Page(login_page, title="StudyBot", url_path="app")],
        position="hidden",
    ).run()
elif needs_groq_key():
    st.navigation(
        [st.Page(groq_setup_page, title="Setup", url_path="setup")],
        position="hidden",
    ).run()
else:
    navigation = st.navigation(
        [
            st.Page(PAGES_DIR / "1_Chat.py",         title="Chat",         icon="💬", default=True),
            st.Page(PAGES_DIR / "2_Files.py",         title="Files",        icon="📁"),
            st.Page(PAGES_DIR / "3_Study.py",         title="Summarise",    icon="📝"),
            st.Page(PAGES_DIR / "4_Quiz.py",          title="Quiz",         icon="🧠"),
            st.Page(PAGES_DIR / "5_Flashcards.py",    title="Flashcards",   icon="🃏"),
            st.Page(PAGES_DIR / "6_Critique.py",      title="Critique",     icon="🔍"),
            # Papers / Reading List hidden until Semantic Scholar API key is configured
            # st.Page(PAGES_DIR / "7_Papers.py",        title="Papers",       icon="📄"),
            # st.Page(PAGES_DIR / "8_Reading_List.py",  title="Reading List", icon="📌"),
            st.Page(PAGES_DIR / "9_Settings.py",      title="Settings",     icon="⚙️"),
            st.Page(PAGES_DIR / "10_Progress.py",     title="Progress",     icon="📊"),
        ]
    )
    try:
        navigation.run()
    except Exception as exc:  # noqa: BLE001
        log.exception("Unhandled page error")
        st.error(
            "Something went wrong on this page. "
            "Try refreshing, or switch to a different page from the sidebar.",
            icon="⚠️",
        )
        with st.expander("Technical details"):
            st.code(traceback.format_exc(), language=None)

    # Sign out button — pinned to the bottom of the sidebar
    logout_button()
