"""Reading List: manage saved papers per module with status and personal notes."""

from __future__ import annotations

import streamlit as st

from study_bot.models import ReadingStatus
from study_bot.services.chats import module_title
from study_bot.ui.layout import get_user_container, inject_style, page_header, sidebar_usage

st.set_page_config(page_title="Reading List — Study Hunter", page_icon="📚", layout="wide")
inject_style()

container = get_user_container()
registry = container.registry

# --- Sidebar ---
_STATUS_LABELS: dict[ReadingStatus, str] = {
    ReadingStatus.TO_READ: "📋 To read",
    ReadingStatus.READING: "📖 Reading",
    ReadingStatus.READ: "✅ Read",
    ReadingStatus.CITED: "📌 Cited",
}
_STATUS_ORDER = list(ReadingStatus)

modules = registry.list_modules()
module_options = ["All modules", *modules]
selected_module = st.sidebar.selectbox(
    "Module",
    module_options,
    format_func=lambda m: "📚 All modules" if m == "All modules" else f"📘 {module_title(m)}",
    key="rl_module",
)

status_filter_options = ["All", *[_STATUS_LABELS[s] for s in _STATUS_ORDER]]
status_filter = st.sidebar.selectbox("Status", status_filter_options, key="rl_status")
selected_status: ReadingStatus | None = None
if status_filter != "All":
    selected_status = next(s for s in _STATUS_ORDER if _STATUS_LABELS[s] == status_filter)

sidebar_usage()

# --- Main ---
page_header(
    "📌",
    "Reading List",
    "Track papers and resources by module — manage what you want to read, are reading, and have cited.",
)
st.caption(
    "Papers you've saved from the Papers page. Update their status as you work through them "
    "and add personal notes."
)

# Fetch entries
module_arg = None if selected_module == "All modules" else selected_module
entries = registry.list_reading_list(module_arg)
if selected_status is not None:
    entries = [e for e in entries if e.status == selected_status]

if not entries:
    if module_arg or selected_status:
        st.info("No papers match the current filter.")
    else:
        st.info("No papers saved yet. Find papers on the **Papers** page and save them here.")
    st.stop()

st.markdown(f"**{len(entries)} paper{'s' if len(entries) != 1 else ''}**")

for entry in entries:
    with st.container(border=True):
        # Title + provider
        title_col, meta_col = st.columns([0.78, 0.22])
        title_col.markdown(f"**[{entry.title}]({entry.url})**")
        badge_parts: list[str] = [entry.provider]
        if entry.module:
            badge_parts.append(module_title(entry.module))
        meta_col.markdown(
            f"<div style='text-align:right;color:var(--text-color-muted,#888);font-size:0.8rem'>"
            + " · ".join(badge_parts)
            + "</div>",
            unsafe_allow_html=True,
        )

        # Authors / year / citations
        meta_parts: list[str] = []
        if entry.authors:
            meta_parts.append(entry.authors)
        if entry.year:
            meta_parts.append(str(entry.year))
        if entry.citation_count is not None:
            meta_parts.append(f"{entry.citation_count:,} citations")
        if meta_parts:
            st.caption(" · ".join(meta_parts))

        # Abstract (collapsible)
        if entry.abstract:
            with st.expander("Abstract"):
                st.write(entry.abstract)

        # Action row: links, status picker, remove
        link_col, pdf_col, status_col, remove_col = st.columns([1, 1, 2, 1])

        link_col.link_button("🔗 View", entry.url, use_container_width=True)

        if entry.pdf_url:
            pdf_col.link_button("📄 PDF", entry.pdf_url, use_container_width=True)
        else:
            pdf_col.button("📄 PDF", key=f"pdf_{entry.entry_id}", disabled=True, use_container_width=True)

        new_status = status_col.selectbox(
            "Status",
            options=list(ReadingStatus),
            index=_STATUS_ORDER.index(entry.status),
            format_func=lambda s: _STATUS_LABELS[s],
            key=f"status_{entry.entry_id}",
            label_visibility="collapsed",
        )
        if new_status != entry.status:
            registry.update_reading_list_status(entry.entry_id, new_status)
            st.rerun()

        if remove_col.button(
            "🗑️", key=f"rm_{entry.entry_id}", help="Remove from reading list", use_container_width=True
        ):
            registry.remove_reading_list_entry(entry.entry_id)
            st.toast("Removed from reading list.")
            st.rerun()

        # Notes (inline, saves on change)
        with st.expander("📝 Notes", expanded=bool(entry.notes)):
            note_val = st.text_area(
                "Your notes",
                value=entry.notes,
                height=80,
                key=f"notes_{entry.entry_id}",
                label_visibility="collapsed",
                placeholder="Your thoughts, key takeaways, questions to follow up…",
            )
            if st.button("Save notes", key=f"save_notes_{entry.entry_id}"):
                registry.update_reading_list_notes(entry.entry_id, note_val)
                st.toast("Notes saved.")
