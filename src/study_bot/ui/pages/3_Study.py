"""Summaries and exam notes generated from the student's materials."""

import streamlit as st

from study_bot.llm.base import LLMError, RateLimitError
from study_bot.services.chats import module_title
from study_bot.ui.layout import ALL_MODULES, get_user_container, inject_style, no_materials_banner, page_header, sidebar_usage

st.set_page_config(page_title="Summarise — Study Hunter", page_icon="📝", layout="wide")
inject_style()

container = get_user_container()

modules = container.registry.list_modules()
if not modules:
    no_materials_banner("Summarise")

sidebar_usage()

# --- Main content ---
page_header(
    "📝",
    "Summarise",
    "Generate summaries and condensed exam notes from your lecture materials.",
)

# Module + week selectors at the top of the main area
col_mod, col_week, _ = st.columns([2, 2, 3])
module = col_mod.selectbox(
    "Module",
    modules,
    format_func=lambda m: f"📘 {module_title(m)}",
    key="study_module",
)

docs = container.registry.list_documents(module=module)
weeks = sorted({d.week for d in docs if d.week is not None})
week_options = [None, *weeks]
week = col_week.selectbox(
    "Week (Summary only)",
    week_options,
    format_func=lambda w: "All weeks" if w is None else f"Week {w}",
    key="study_week",
)

st.divider()

tab_summary, tab_exam = st.tabs(["📋 Summary", "📝 Exam Notes"])

# ── Summary tab ──────────────────────────────────────────────────────────────
with tab_summary:
    scope = f"Week {week}" if week else "all weeks"
    st.caption(f"**{module_title(module)}** · {scope}")

    col_btn, col_regen = st.columns([1, 1])
    generate = col_btn.button(
        "✨ Generate summary", key="gen_summary", type="primary", use_container_width=True
    )
    regenerate = col_regen.button(
        "🔄 Regenerate", key="regen_summary", use_container_width=True,
        help="Discard the cached version and regenerate from materials."
    )

    cache_key = f"summary_text_{module}_{week}"
    if generate or regenerate or cache_key in st.session_state:
        if generate or regenerate:
            try:
                with st.spinner("Reading your materials and generating summary…"):
                    text = container.study.summarise(module, week, force=regenerate)
                st.session_state[cache_key] = text
            except RateLimitError as e:
                st.warning(f"⏳ {e}")
                st.stop()
            except LLMError as e:
                st.error(str(e))
                st.stop()

        text = st.session_state.get(cache_key, "")
        if text:
            st.markdown(text)
            st.download_button(
                "⬇ Download as Markdown",
                data=text,
                file_name=f"summary_{module}_week{week or 'all'}.md",
                mime="text/markdown",
                key="dl_summary",
            )
    else:
        st.info("Choose a module (and optionally a week) then click **Generate summary**.")

# ── Exam Notes tab ────────────────────────────────────────────────────────────
with tab_exam:
    st.caption(f"**{module_title(module)}** · all weeks")

    col_btn2, col_regen2 = st.columns([1, 1])
    generate2 = col_btn2.button(
        "✨ Generate exam notes", key="gen_exam", type="primary", use_container_width=True
    )
    regenerate2 = col_regen2.button(
        "🔄 Regenerate", key="regen_exam", use_container_width=True,
        help="Discard cached exam notes and regenerate."
    )

    exam_key = f"exam_text_{module}"
    if generate2 or regenerate2 or exam_key in st.session_state:
        if generate2 or regenerate2:
            try:
                with st.spinner("Generating condensed exam notes…"):
                    text2 = container.study.exam_notes(module, force=regenerate2)
                st.session_state[exam_key] = text2
            except RateLimitError as e:
                st.warning(f"⏳ {e}")
                st.stop()
            except LLMError as e:
                st.error(str(e))
                st.stop()

        text2 = st.session_state.get(exam_key, "")
        if text2:
            st.markdown(text2)
            st.download_button(
                "⬇ Download as Markdown",
                data=text2,
                file_name=f"exam_notes_{module}.md",
                mime="text/markdown",
                key="dl_exam",
            )
    else:
        st.info("Click **Generate exam notes** to create condensed revision notes for the whole module.")
