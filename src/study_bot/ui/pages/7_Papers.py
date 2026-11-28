"""Paper Finder: search arXiv and Semantic Scholar, add open-access papers to your library."""

from __future__ import annotations

import uuid

import streamlit as st

from study_bot.models import ReadingListEntry, WebSource
from study_bot.services.chats import module_title
from study_bot.ui.layout import get_user_container, inject_style, page_header, sidebar_usage

st.set_page_config(page_title="Papers — Study Hunter", page_icon="📄", layout="wide")
inject_style()

container = get_user_container()

# --- Sidebar ---
modules = container.registry.list_modules()
sidebar_usage()

# --- Main ---
page_header(
    "📄",
    "Papers",
    "Search arXiv and Semantic Scholar for any topic — not just your modules. "
    "Import papers into your notes or bookmark them to read later.",
)

# ── Search bar ─────────────────────────────────────────────────────────────────
col_q, col_btn = st.columns([5, 1])
query = col_q.text_input(
    "Search query",
    placeholder="Search any topic — e.g. 'transformer attention', 'AI ethics', 'neural networks'",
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
    st.info("💡 Type any topic above and hit **Search** — you don't need to have uploaded anything first.")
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

        # Action row: View | PDF | Add to library | Save to reading list
        link_col, pdf_col, add_col, rl_col = st.columns([1, 1, 2, 2])

        link_col.link_button("🔗 View", paper.url, use_container_width=True)

        if paper.pdf_url:
            pdf_col.link_button("📄 PDF", paper.pdf_url, use_container_width=True)
        else:
            pdf_col.button("📄 PDF", key=f"pdf_{i}", disabled=True, use_container_width=True)

        # "Add to library" — download & ingest PDF
        if str(i) in add_results:
            add_col.success(add_results[str(i)], icon="✅")
        else:
            with add_col.popover(
                "📥 Import to my notes",
                use_container_width=True,
                disabled=not modules or not paper.pdf_url,
                help=(
                    "No open-access PDF available for this paper" if not paper.pdf_url
                    else ("Go to Files page and create a subject folder first" if not modules else None)
                ),
            ):
                if modules and paper.pdf_url:
                    module_options = modules
                    chosen_module = st.selectbox(
                        "Save under subject",
                        module_options,
                        format_func=lambda f: f"📘 {f}",
                        key=f"mod_{i}",
                    )
                    if st.button(
                        "📥 Download & add to my notes",
                        key=f"add_{i}",
                        type="primary",
                        use_container_width=True,
                    ):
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

        # "Save to reading list" — metadata-only save
        rl_results: dict[str, str] = st.session_state.get("paper_rl_results", {})
        if str(i) in rl_results:
            rl_col.success(rl_results[str(i)], icon="📌")
        else:
            with rl_col.popover(
                "🔖 Save for later",
                use_container_width=True,
                disabled=not modules,
                help="Go to Files page and create a subject folder first" if not modules else None,
            ):
                if modules:
                    rl_module_options = modules
                    rl_module = st.selectbox(
                        "Save under subject",
                        rl_module_options,
                        format_func=lambda f: f"📘 {f}",
                        key=f"rl_mod_{i}",
                    )
                    if st.button(
                        "🔖 Bookmark this paper",
                        key=f"rl_{i}",
                        type="primary",
                        use_container_width=True,
                    ):
                        from datetime import UTC, datetime
                        entry = ReadingListEntry(
                            entry_id=str(uuid.uuid4()),
                            module=rl_module,
                            title=paper.title,
                            authors=paper.authors,
                            year=paper.year,
                            url=paper.url,
                            pdf_url=paper.pdf_url,
                            doi=paper.doi,
                            arxiv_id=paper.arxiv_id,
                            abstract=paper.text or None,
                            provider=paper.provider,
                            citation_count=paper.citation_count,
                            added_at=datetime.now(UTC).isoformat(timespec="seconds"),
                        )
                        container.registry.add_reading_list_entry(entry)
                        rl_results[str(i)] = f"Saved to {rl_module}"
                        st.session_state["paper_rl_results"] = rl_results
                        st.rerun()
