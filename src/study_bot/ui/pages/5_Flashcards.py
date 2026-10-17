"""Flashcard review and CSV export for Anki."""

import csv
import io

import streamlit as st

from study_bot.llm.base import LLMError, RateLimitError
from study_bot.models import Flashcard
from study_bot.services.chats import module_title
from study_bot.ui.layout import get_container, inject_style, sidebar_usage

st.set_page_config(page_title="Flashcards — Study Bot", page_icon="🃏", layout="centered")
inject_style()

container = get_container()

# --- Sidebar ---
modules = container.registry.list_modules()
if not modules:
    st.info("No materials yet. Ingest some files first.")
    st.stop()

module = st.sidebar.selectbox(
    "Module",
    modules,
    format_func=lambda m: f"📘 {module_title(m)}",
    key="fc_module",
)
docs = container.registry.list_documents(module=module)
weeks = sorted({d.week for d in docs if d.week is not None})
week = st.sidebar.selectbox(
    "Week",
    [None, *weeks],
    format_func=lambda w: "All weeks" if w is None else f"Week {w}",
    key="fc_week",
)

sidebar_usage()

st.title("🃏 Flashcards")

# ── State keys ───────────────────────────────────────────────────────────────
CARDS_KEY = "fc_cards"
INDEX_KEY = "fc_index"
FLIPPED_KEY = "fc_flipped"


def _reset_cards() -> None:
    for k in (CARDS_KEY, INDEX_KEY, FLIPPED_KEY):
        st.session_state.pop(k, None)


# ── Generate phase ────────────────────────────────────────────────────────────
scope = f"Week {week}" if week else "all weeks"
col_gen, col_regen, col_new = st.columns([2, 1, 1])
generate = col_gen.button("✨ Generate flashcards", type="primary", use_container_width=True)
regen = col_regen.button("🔄 Regenerate", use_container_width=True, help="Discard cache and regenerate.")
if col_new.button("↩ Reset", use_container_width=True):
    _reset_cards()
    st.rerun()

if generate or regen or CARDS_KEY not in st.session_state:
    if generate or regen:
        try:
            with st.spinner("Generating flashcards…"):
                cards = container.study.generate_flashcards(module, week, force=regen)
            if not cards:
                st.warning("No materials found for the selected module/week.")
                st.stop()
            st.session_state[CARDS_KEY] = [c.model_dump() for c in cards]
            st.session_state[INDEX_KEY] = 0
            st.session_state[FLIPPED_KEY] = False
        except RateLimitError as e:
            st.warning(f"⏳ {e}")
            st.stop()
        except LLMError as e:
            st.error(str(e))
            st.stop()
    elif CARDS_KEY not in st.session_state:
        st.caption(f"**{module_title(module)}** · {scope}")
        st.info("Click **Generate flashcards** to create cards from your materials.")
        st.stop()

cards: list[Flashcard] = [Flashcard.model_validate(c) for c in st.session_state[CARDS_KEY]]
idx: int = st.session_state.get(INDEX_KEY, 0)
flipped: bool = st.session_state.get(FLIPPED_KEY, False)
total = len(cards)

if idx >= total:
    st.session_state[INDEX_KEY] = 0
    idx = 0

card = cards[idx]

# ── Progress ──────────────────────────────────────────────────────────────────
st.caption(f"**{module_title(module)}** · {scope} · {total} cards · topic: *{card.topic}*")
st.progress((idx + 1) / total, text=f"Card {idx + 1} of {total}")

# ── Card display ──────────────────────────────────────────────────────────────
with st.container(border=True):
    if not flipped:
        st.markdown(f"### {card.front}")
        st.caption("Click **Reveal** to see the answer.")
    else:
        st.markdown(f"### {card.front}")
        st.divider()
        st.markdown(card.back)

# ── Controls ──────────────────────────────────────────────────────────────────
col_prev, col_flip, col_next = st.columns([1, 2, 1])

def _prev() -> None:
    st.session_state[INDEX_KEY] = max(0, idx - 1)
    st.session_state[FLIPPED_KEY] = False

def _next() -> None:
    st.session_state[INDEX_KEY] = min(total - 1, idx + 1)
    st.session_state[FLIPPED_KEY] = False

def _flip() -> None:
    st.session_state[FLIPPED_KEY] = not flipped

col_prev.button("← Previous", on_click=_prev, disabled=idx == 0, use_container_width=True)
col_flip.button(
    "🙈 Hide" if flipped else "👁 Reveal",
    on_click=_flip,
    type="primary",
    use_container_width=True,
)
col_next.button("Next →", on_click=_next, disabled=idx == total - 1, use_container_width=True)

# ── CSV export ────────────────────────────────────────────────────────────────
st.divider()
buf = io.StringIO()
writer = csv.writer(buf)
writer.writerow(["Front", "Back", "Topic", "Tags"])
for c in cards:
    tags = module + (f" week{week}" if week else "")
    writer.writerow([c.front, c.back, c.topic, tags])

st.download_button(
    "⬇ Export all as CSV (Anki)",
    data=buf.getvalue(),
    file_name=f"flashcards_{module}_week{week or 'all'}.csv",
    mime="text/csv",
    help="Import into Anki: File → Import → choose the CSV, set fields Front / Back / Tags.",
)
