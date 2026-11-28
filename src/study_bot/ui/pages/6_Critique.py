"""Draft critique: paste or upload an essay draft and get structured feedback."""

import streamlit as st

from study_bot.llm.base import LLMError, RateLimitError
from study_bot.retrieval.retriever import SearchFilters
from study_bot.services.chats import module_title
from study_bot.ui.layout import ALL_MODULES, get_user_container, inject_style, page_header, render_sources, sidebar_usage

st.set_page_config(page_title="Critique — Study Hunter", page_icon="🔍", layout="wide")
inject_style()

container = get_user_container()

# --- Sidebar ---
modules = container.registry.list_modules()

module_options = [ALL_MODULES, *modules]
module = st.sidebar.selectbox(
    "Check against",
    module_options,
    format_func=lambda m: "📚 All modules" if m == ALL_MODULES else f"📘 {module_title(m)}",
    key="critique_module",
    help="Narrow which materials are searched for your draft's topic.",
)
filters = SearchFilters(module=None if module == ALL_MODULES else module)

sidebar_usage()

# --- Main ---
page_header(
    "🔍",
    "Draft Critique",
    "Paste your essay or report draft for structured feedback grounded in your course materials.",
)
st.caption(
    "Paste your draft below. Study Hunter will retrieve the most relevant passages from your "
    "materials and give structured feedback — gaps, unsupported claims, missing concepts and "
    "sources to check. **It will not rewrite your work.**"
)

if not modules:
    st.warning(
        "⚠️ No materials uploaded yet — upload lecture slides or notes on the **Files** page "
        "first. Critique works best when it can compare your draft against your course content.",
        icon="📁",
    )

# ── Input ─────────────────────────────────────────────────────────────────────
input_tab, upload_tab = st.tabs(["✏️ Paste draft", "📄 Upload file"])

draft = ""

with input_tab:
    draft_input = st.text_area(
        "Your draft",
        height=300,
        placeholder="Paste your essay, paragraph or section here…",
        label_visibility="collapsed",
        key="critique_draft_text",
    )
    if draft_input:
        draft = draft_input

with upload_tab:
    uploaded = st.file_uploader(
        "Upload a plain-text or Word file",
        type=["txt", "md", "docx"],
        label_visibility="collapsed",
        key="critique_upload",
    )
    if uploaded:
        if uploaded.name.endswith(".docx"):
            try:
                from docx import Document
                doc = Document(uploaded)
                draft = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
            except Exception as e:
                st.error(f"Could not read the Word file: {e}")
        else:
            draft = uploaded.read().decode("utf-8", errors="replace")
        if draft:
            with st.expander("Preview uploaded text"):
                st.text(draft[:2000] + ("…" if len(draft) > 2000 else ""))

# ── Word count ────────────────────────────────────────────────────────────────
if draft:
    wc = len(draft.split())
    st.caption(f"Draft: **{wc:,} words**")

# ── Submit ────────────────────────────────────────────────────────────────────
col_btn, col_clear = st.columns([3, 1])
submit = col_btn.button(
    "✨ Critique my draft",
    type="primary",
    disabled=not draft.strip(),
    use_container_width=True,
)
if col_clear.button("Clear", use_container_width=True):
    st.session_state.pop("critique_result", None)
    st.session_state.pop("critique_draft_text", None)
    st.rerun()

# ── Results ───────────────────────────────────────────────────────────────────
if submit and draft.strip():
    try:
        with st.spinner("Retrieving your materials and analysing the draft…"):
            answer = container.critique.critique(draft, filters)
        st.session_state["critique_result"] = answer.model_dump()
    except RateLimitError as e:
        st.warning(f"⏳ {e}")
        st.stop()
    except LLMError as e:
        st.error(str(e))
        st.stop()

if "critique_result" in st.session_state:
    from study_bot.models import Answer
    answer = Answer.model_validate(st.session_state["critique_result"])

    if not answer.grounded:
        st.warning(answer.text)
    else:
        st.divider()
        st.markdown(answer.text)
        render_sources(answer.sources)

        st.download_button(
            "⬇ Download feedback as Markdown",
            data=answer.text,
            file_name="critique_feedback.md",
            mime="text/markdown",
        )
elif not submit:
    if not modules:
        st.info("No materials yet — ingest some files first, then paste your draft.")
    else:
        st.info("Paste or upload your draft above, then click **Critique my draft**.")
