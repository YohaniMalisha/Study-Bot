"""Paper Finder: search arXiv and Semantic Scholar, add open-access papers to your library."""

from __future__ import annotations

import streamlit as st

from study_bot.models import WebSource
from study_bot.services.chats import module_title
from study_bot.ui.layout import get_container, inject_style, sidebar_usage

st.set_page_config(page_title="Papers — Study Bot", page_icon="📄", layout="wide")
inject_style()

container = get_container()

# --- Sidebar ---
modules = container.registry.list_modules()
sidebar_usage()

# --- Main ---
st.title("📄 Paper Finder")
st.caption(
    "Search arXiv and Semantic Scholar for papers relevant to your study topics. "
    "Click **Add to library** to download and ingest an open-access PDF. "
    "Papers come from free public APIs — results may vary."
)

# ── Search bar ─────────────────────────────────────────────────────────────────
col_q, col_btn = st.columns([5, 1])
query = col_q.text_input(
    "Search query",
    placeholder="e.g. attention mechanism transformers",
    label_visibility="collapsed",
    key="paper_query",
)
search = col_btn.button("Search", type="primary", use_container_width=True)

if container.web.notices:
    for notice in container.web.notices:
        st.caption(f"ℹ️ {notice}")

# ── Run search ─────────────────────────────────────────────────────────────────
if search and query.strip():
    with st.spinner("Searching arXiv and Semantic Scholar…"):
        all_results = container.web.search(query.strip())
    papers = [r for r in all_results if r.kind == "paper"]
    st.session_state["paper_results"] = [p.model_dump() for p in papers]
    st.session_state.pop("paper_add_results", None)

# ── Results ────────────────────────────────────────────────────────────────────
raw = st.session_state.get("paper_results")
if raw is None:
    st.info("Enter a search query above to find relevant papers.")
    st.stop()

papers: list[WebSource] = [WebSource.model_validate(r) for r in raw]

if not papers:
    st.warning("No papers found. Try different keywords.")
    st.stop()

st.markdown(f"**{len(papers)} paper{'s' if len(papers) != 1 else ''} found**")

add_results: dict[int, str] = st.session_state.get("paper_add_results", {})

for i, paper in enumerate(papers):
    with st.container(border=True):
        # Title row
        title_col, badge_col = st.columns([0.82, 0.18])
        title_col.markdown(f"**[{paper.title}]({paper.url})**")
        badge_col.markdown(
            f"<div style='text-align:right;color:var(--text-color-muted,#888);font-size:0.8rem'>"
            f"{paper.provider}</div>",
            unsafe_allow_html=True,
        )

        # Meta row: authors · year · citations
        meta_parts: list[str] = []
        if paper.authors:
            meta_parts.append(paper.authors)
        if paper.year:
            meta_parts.append(str(paper.year))
        if paper.citation_count is not None:
            meta_parts.append(f"{paper.citation_count:,} citations")
        if meta_parts:
            st.caption(" · ".join(meta_parts))

        # Abstract
        if paper.text:
            with st.expander("Abstract"):
                st.write(paper.text)

        # Action row
        link_col, pdf_col, add_col = st.columns([1, 1, 2])

        link_col.link_button("🔗 View", paper.url, use_container_width=True)

        if paper.pdf_url:
            pdf_col.link_button("📄 PDF", paper.pdf_url, use_container_width=True)
        else:
            pdf_col.button("📄 PDF", key=f"pdf_{i}", disabled=True, use_container_width=True)

        # "Add to library" — popover with module picker
        if str(i) in add_results:
            add_col.success(add_results[str(i)], icon="✅")
        else:
            with add_col.popover(
                "＋ Add to library",
                use_container_width=True,
                disabled=not modules,
                help="Ingest this module to a folder first" if not modules else None,
            ):
                if not modules:
                    st.info("No modules yet — add some files on the Files page first.")
                else:
                    module_options = [m.folder for m in modules]
                    chosen_module = st.selectbox(
                        "Module",
                        module_options,
                        format_func=lambda f: f"📘 {f}",
                        key=f"mod_{i}",
                    )
                    if not paper.pdf_url:
                        st.warning(
                            "No open-access PDF available. Reading list support is coming soon."
                        )
                    confirm = st.button(
                        "Download & ingest PDF",
                        key=f"add_{i}",
                        type="primary",
                        disabled=not paper.pdf_url,
                        use_container_width=True,
                    )
                    if confirm and chosen_module:
                        with st.spinner(f"Downloading '{paper.title[:50]}…'"):
                            try:
                                result = container.library.add_paper(chosen_module, paper)
                                msg = (
                                    f"Added to {chosen_module} ({result.chunks} chunks)"
                                    if result.status != "failed"
                                    else f"Failed: {result.error}"
                                )
                                add_results[str(i)] = msg
                                st.session_state["paper_add_results"] = add_results
                                st.rerun()
                            except (ValueError, Exception) as exc:  # noqa: BLE001
                                st.error(str(exc))
