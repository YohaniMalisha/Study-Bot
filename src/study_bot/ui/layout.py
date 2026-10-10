"""Shared UI helpers: cached app components, styling, sidebar, and source rendering."""

from pathlib import Path

import streamlit as st

from study_bot.container import Container
from study_bot.models import SourceRef, WebSourceRef
from study_bot.retrieval.retriever import SearchFilters
from study_bot.services.chats import module_title

ALL_MODULES = "All modules"
STYLE_FILE = Path(__file__).parent / "style.css"


@st.cache_resource
def get_container() -> Container:
    """One container per server process, so the embedding model loads only once."""
    return Container()


def inject_style() -> None:
    """Small CSS layer on top of the theme in .streamlit/config.toml."""
    st.html(f"<style>{STYLE_FILE.read_text(encoding='utf-8')}</style>")


# --- Chat selection (kept in session state and mirrored in the URL so refresh keeps it) ---


def current_chat_id() -> str | None:
    """The open chat, or None for a new, unsaved chat."""
    if "chat_id" not in st.session_state:
        st.session_state.chat_id = st.query_params.get("chat")
    return st.session_state.chat_id


def open_chat(chat_id: str | None) -> None:
    """Switch to a chat (None = new chat)."""
    st.session_state.chat_id = chat_id
    st.session_state.pop("pending", None)
    st.session_state.pop("failed", None)
    if chat_id:
        st.query_params["chat"] = chat_id
    else:
        st.query_params.pop("chat", None)


# --- Sidebar ---


def sidebar_settings() -> tuple[SearchFilters, bool]:
    """Module filter and web toggle. Returns (filters, include_web)."""
    container = get_container()
    modules = container.registry.list_modules()
    module = st.sidebar.selectbox(
        "Search in",
        [ALL_MODULES, *modules],
        key="filter_module",
        format_func=lambda m: f"📚 {m}" if m == ALL_MODULES else f"📘 {module_title(m)}",
    )
    include_web = st.sidebar.toggle(
        "🌐 Include web sources",
        value=True,
        key="include_web",
        help="Adds Wikipedia articles and academic papers (arXiv, Semantic Scholar), "
        "clearly labelled [W1], [W2]. Free; uses no extra Gemini requests.",
    )
    if include_web:
        for notice in container.web.notices:
            st.sidebar.caption(f"ⓘ {notice}")
    return SearchFilters(module=None if module == ALL_MODULES else module), include_web


def sidebar_history(active_id: str | None) -> None:
    """Saved chats grouped by recency; click to reopen."""
    groups = get_container().chats.recent()
    if not groups:
        st.sidebar.caption("Your chats will appear here.")
        return
    for label, chats in groups:
        st.sidebar.caption(label)
        for chat in chats:
            active = chat.id == active_id
            st.sidebar.button(
                chat.title,
                key=f"chat-{chat.id}",
                icon=":material/chat_bubble:" if active else ":material/chat_bubble_outline:",
                type="secondary" if active else "tertiary",
                width="stretch",
                on_click=open_chat,
                args=(chat.id,),
            )


def sidebar_usage() -> None:
    """Today's Gemini request count, with a warning past the configured level."""
    container = get_container()
    usage = container.registry.usage_today()
    limit = container.settings.llm_daily_request_warning
    st.sidebar.divider()
    st.sidebar.caption(
        f"⚡ Gemini today: **{usage.requests}** requests"
        + (f" ({usage.rate_limited} rate-limited)" if usage.rate_limited else "")
    )
    if usage.requests >= limit:
        st.sidebar.warning(f"Past the daily warning level ({limit} requests).")


# --- Sources ---


def render_sources(sources: list[SourceRef]) -> None:
    """Expandable list of numbered sources from the student's materials."""
    if not sources:
        return
    cited = sum(s.cited for s in sources)
    with st.expander(f"📚 Your materials · {cited} cited of {len(sources)}"):
        for s in sorted(sources, key=lambda s: (not s.cited, s.number)):
            location = f" · {s.location_label}" if s.location_label else ""
            name = s.source_file.rsplit("/", 1)[-1]
            mark = "✅ " if s.cited else ""
            st.markdown(f"{mark}**[{s.number}]** {name}{location}")
            st.caption(f"{s.snippet}  \n_relevance {s.score:.2f}_")


def render_web_sources(refs: list[WebSourceRef]) -> None:
    """Expandable list of web sources with links."""
    if not refs:
        return
    cited = sum(r.cited for r in refs)
    with st.expander(f"🌐 Web · {cited} cited of {len(refs)}"):
        for ref in sorted(refs, key=lambda r: (not r.cited, r.number)):
            s = ref.source
            icon = "📖" if s.kind == "wikipedia" else "📄"
            mark = "✅ " if ref.cited else ""
            st.markdown(f"{mark}**[W{ref.number}]** {icon} [{s.title}]({s.url})")
            meta = [s.provider]
            if s.authors:
                meta.append(s.authors)
            if s.year:
                meta.append(str(s.year))
            if s.citation_count is not None:
                meta.append(f"{s.citation_count:,} citations")
            pdf = f" · [PDF]({s.pdf_url})" if s.pdf_url else ""
            snippet = s.text if len(s.text) <= 300 else s.text[:300].rsplit(" ", 1)[0] + "…"
            st.caption(" · ".join(meta) + pdf + f"  \n{snippet}")
