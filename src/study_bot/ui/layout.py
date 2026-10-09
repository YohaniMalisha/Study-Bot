"""Shared UI helpers: cached app components, sidebar filters and usage, source rendering."""

import streamlit as st

from study_bot.container import Container
from study_bot.models import SourceRef
from study_bot.retrieval.retriever import SearchFilters

ALL_MODULES = "All modules"


@st.cache_resource
def get_container() -> Container:
    """One container per server process, so the embedding model loads only once."""
    return Container()


def sidebar_filters() -> SearchFilters:
    """Module / week filters shown in the sidebar; values persist across pages."""
    container = get_container()
    modules = [ALL_MODULES, *container.registry.list_modules()]
    module = st.sidebar.selectbox("Module", modules, key="filter_module")
    week = st.sidebar.number_input(
        "Week (0 = all)", min_value=0, max_value=52, step=1, key="filter_week"
    )
    return SearchFilters(
        module=None if module == ALL_MODULES else module,
        week=int(week) or None,
    )


def sidebar_usage() -> None:
    """Today's Gemini request count, with a warning past the configured level."""
    container = get_container()
    usage = container.registry.usage_today()
    limit = container.settings.llm_daily_request_warning
    st.sidebar.divider()
    st.sidebar.caption(
        f"Gemini today: **{usage.requests}** requests"
        + (f" ({usage.rate_limited} rate-limited)" if usage.rate_limited else "")
    )
    if usage.requests >= limit:
        st.sidebar.warning(f"Past the daily warning level ({limit} requests).")


def render_sources(sources: list[SourceRef]) -> None:
    """Expandable list of numbered sources; cited ones are marked."""
    if not sources:
        return
    cited = sum(s.cited for s in sources)
    with st.expander(f"Sources from your materials ({cited} cited, {len(sources)} retrieved)"):
        for s in sources:
            location = f" · {s.location_label}" if s.location_label else ""
            mark = "✅ " if s.cited else ""
            st.markdown(f"{mark}**[{s.number}]** `{s.source_file}`{location}")
            st.caption(f"{s.snippet}  \n_relevance {s.score:.2f}_")
