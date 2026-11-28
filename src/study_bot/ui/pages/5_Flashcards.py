"""Flashcard review (Browse + Spaced-repetition Review) and PDF export."""

import csv
import io
import json
import textwrap
from datetime import date

import pymupdf as fitz  # PyMuPDF
import streamlit as st

from study_bot.llm.base import LLMError, RateLimitError
from study_bot.models import Flashcard
from study_bot.services.chats import module_title
from study_bot.ui.layout import get_user_container, inject_style, no_materials_banner, page_header, sidebar_usage

st.set_page_config(page_title="Flashcards — Study Hunter", page_icon="🃏", layout="centered")
inject_style()

container = get_user_container()

# --- Sidebar ---
modules = container.registry.list_modules()
if not modules:
    no_materials_banner("Flashcards")

module = st.sidebar.selectbox(
    "Module",
    modules,
    format_func=lambda m: f"📘 {module_title(m)}",
    key="fc_module",
)

due_total = container.registry.due_count()
due_module = container.registry.due_count(module)

if due_total:
    st.sidebar.markdown(
        f"<div style='background:rgba(124,58,237,.15);border:1px solid rgba(167,139,250,.3);"
        f"border-radius:8px;padding:.45rem .85rem;font-size:.82rem;color:#c4b5fd;margin-bottom:.4rem'>"
        f"📆 <b>{due_module}</b> card{'s' if due_module != 1 else ''} due in this module"
        f"{'&nbsp;·&nbsp;<b>' + str(due_total) + '</b> total' if due_total != due_module else ''}"
        f"</div>",
        unsafe_allow_html=True,
    )

sidebar_usage()

page_header(
    "🃏",
    "Flashcards",
    "AI-generated revision cards with spaced repetition — the proven way to retain more.",
)

# ── State keys ───────────────────────────────────────────────────────────────
CARDS_KEY   = "fc_cards"
SET_ID_KEY  = "fc_set_id"
INDEX_KEY   = "fc_index"
FLIPPED_KEY = "fc_flipped"

# Review-mode state
REV_QUEUE_KEY   = "fc_rev_queue"   # list of {set_id, card_index, card: dict}
REV_IDX_KEY     = "fc_rev_idx"
REV_FLIPPED_KEY = "fc_rev_flipped"
REV_DONE_KEY    = "fc_rev_done"    # count of cards rated this session


def _reset_cards() -> None:
    for k in (CARDS_KEY, SET_ID_KEY, INDEX_KEY, FLIPPED_KEY):
        st.session_state.pop(k, None)


def _reset_review() -> None:
    for k in (REV_QUEUE_KEY, REV_IDX_KEY, REV_FLIPPED_KEY, REV_DONE_KEY):
        st.session_state.pop(k, None)


# ── Tabs ─────────────────────────────────────────────────────────────────────
tab_browse, tab_review = st.tabs(["✨ Generate & Browse", f"📆 Review ({due_module} due)"])


# ═══════════════════════════════════════════════════════════════════════════════
# TAB 1 — Browse / Generate
# ═══════════════════════════════════════════════════════════════════════════════
with tab_browse:
    scope = "all weeks"
    col_gen, col_regen, col_new = st.columns([2, 1, 1])
    generate = col_gen.button("✨ Generate flashcards", type="primary", use_container_width=True)
    regen    = col_regen.button("🔄 Regenerate", use_container_width=True, help="Discard cache and regenerate.")
    if col_new.button("↩ Reset", use_container_width=True):
        _reset_cards()
        st.rerun()

    if generate or regen or CARDS_KEY not in st.session_state:
        if generate or regen:
            try:
                with st.spinner("Generating flashcards…"):
                    cards = container.study.generate_flashcards(module, None, force=regen)
                if not cards:
                    st.warning("No materials found for the selected module.")
                    st.stop()
                # derive the set_id the service used (check most recent for this module)
                sets = container.registry.list_flashcard_sets(module)
                set_id = sets[0]["id"] if sets else None
                st.session_state[CARDS_KEY]   = [c.model_dump() for c in cards]
                st.session_state[SET_ID_KEY]  = set_id
                st.session_state[INDEX_KEY]   = 0
                st.session_state[FLIPPED_KEY] = False
                # Auto-enroll all cards in spaced repetition
                if set_id:
                    container.registry.init_card_reviews(set_id, module, len(cards))
                st.success(f"✅ {len(cards)} flashcards generated and added to spaced repetition.")
            except RateLimitError as e:
                st.warning(f"⏳ {e}")
                st.stop()
            except LLMError as e:
                st.error(str(e))
                st.stop()
        elif CARDS_KEY not in st.session_state:
            # Try to load the most recent set from DB
            sets = container.registry.list_flashcard_sets(module)
            if sets:
                latest = sets[0]
                cards_raw = json.loads(latest["cards"])
                st.session_state[CARDS_KEY]   = cards_raw
                st.session_state[SET_ID_KEY]  = latest["id"]
                st.session_state[INDEX_KEY]   = 0
                st.session_state[FLIPPED_KEY] = False
                container.registry.init_card_reviews(latest["id"], module, len(cards_raw))
            else:
                st.caption(f"**{module_title(module)}** · {scope}")
                st.info("Click **Generate flashcards** to create cards from your materials.")
                st.stop()

    cards: list[Flashcard] = [Flashcard.model_validate(c) for c in st.session_state[CARDS_KEY]]
    idx: int      = st.session_state.get(INDEX_KEY, 0)
    flipped: bool = st.session_state.get(FLIPPED_KEY, False)
    total = len(cards)

    if idx >= total:
        st.session_state[INDEX_KEY] = 0
        idx = 0

    card = cards[idx]

    st.caption(f"**{module_title(module)}** · {scope} · {total} cards · topic: *{card.topic}*")
    st.progress((idx + 1) / total, text=f"Card {idx + 1} of {total}")

    with st.container(border=True):
        if not flipped:
            st.markdown(f"### {card.front}")
            st.caption("Click **Reveal** to see the answer.")
        else:
            st.markdown(f"### {card.front}")
            st.divider()
            st.markdown(card.back)

    col_prev, col_flip, col_next = st.columns([1, 2, 1])

    def _prev() -> None:
        st.session_state[INDEX_KEY]   = max(0, idx - 1)
        st.session_state[FLIPPED_KEY] = False

    def _next() -> None:
        st.session_state[INDEX_KEY]   = min(total - 1, idx + 1)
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

    # ── PDF / CSV export ──────────────────────────────────────────────────────
    st.divider()

    def _make_pdf(cards_list: list[Flashcard], module_name: str, scope: str) -> bytes:
        W, H = 595, 842
        MARGIN = 40
        CARD_H = 330
        GAP    = 22
        COL_W  = W - 2 * MARGIN
        PURPLE = (0.49, 0.23, 0.93)
        CYAN   = (0.02, 0.71, 0.83)
        DARK   = (0.09, 0.09, 0.14)
        MUTED  = (0.55, 0.55, 0.65)

        doc = fitz.open()

        def _wrap(text: str, width: int = 72) -> str:
            return "\n".join(textwrap.wrap(text, width=width))

        def _draw_card(page: fitz.Page, y0: float, c: Flashcard) -> None:
            y1   = y0 + CARD_H
            rect = fitz.Rect(MARGIN, y0, MARGIN + COL_W, y1)
            page.draw_rect(rect, color=PURPLE, fill=(0.97, 0.96, 1.0), width=1.5)

            tw = fitz.TextWriter(page.rect)
            tw.append((MARGIN + COL_W - 6 - len(c.topic[:30]) * 5.2, y0 + 14),
                      c.topic[:30], fitz.Font("Helvetica-Oblique"), fontsize=8)
            tw.write_text(page, color=MUTED)

            tw2 = fitz.TextWriter(page.rect)
            tw2.append((MARGIN + 12, y0 + 18), "Q", fitz.Font("Helvetica-Bold"), fontsize=11)
            tw2.write_text(page, color=PURPLE)

            ty = y0 + 34
            for line in _wrap(c.front, 75).split("\n")[:5]:
                page.insert_text((MARGIN + 12, ty), line, fontname="helv", fontsize=11, color=DARK)
                ty += 15

            div_y = y0 + CARD_H // 2 - 4
            page.draw_line((MARGIN + 12, div_y), (MARGIN + COL_W - 12, div_y), color=PURPLE, width=0.5)

            tw3 = fitz.TextWriter(page.rect)
            tw3.append((MARGIN + 12, div_y + 16), "A", fitz.Font("Helvetica-Bold"), fontsize=11)
            tw3.write_text(page, color=CYAN)

            ty2 = div_y + 30
            for line in _wrap(c.back, 75).split("\n")[:7]:
                page.insert_text((MARGIN + 12, ty2), line, fontname="helv", fontsize=10, color=DARK)
                ty2 += 13

        for i in range(0, len(cards_list), 2):
            page = doc.new_page(width=W, height=H)
            page.insert_text((MARGIN, 28),
                             f"Study Hunter Flashcards  ·  {module_name}  ·  {scope}",
                             fontname="helv", fontsize=9, color=MUTED)
            page.insert_text((W - MARGIN - 60, 28), date.today().isoformat(),
                             fontname="helv", fontsize=9, color=MUTED)
            page.draw_line((MARGIN, 34), (W - MARGIN, 34), color=PURPLE, width=0.4)
            _draw_card(page, 44, cards_list[i])
            if i + 1 < len(cards_list):
                _draw_card(page, 44 + CARD_H + GAP, cards_list[i + 1])
            pg_num   = i // 2 + 1
            pg_total = (len(cards_list) + 1) // 2
            page.insert_text((W // 2 - 20, H - 20), f"{pg_num} / {pg_total}",
                             fontname="helv", fontsize=8, color=MUTED)

        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    def _make_anki_csv(cards_list: list[Flashcard]) -> bytes:
        buf    = io.StringIO()
        writer = csv.writer(buf, delimiter="\t", quoting=csv.QUOTE_ALL, lineterminator="\n")
        for c in cards_list:
            writer.writerow([c.front, c.back])
        return buf.getvalue().encode("utf-8")

    pdf_bytes = _make_pdf(cards, module_title(module), scope)
    csv_bytes = _make_anki_csv(cards)

    col_pdf, col_csv = st.columns(2)
    col_pdf.download_button(
        "⬇️ Export as PDF", data=pdf_bytes,
        file_name=f"flashcards_{module}_all.pdf", mime="application/pdf",
        use_container_width=True,
    )
    col_csv.download_button(
        "📇 Export for Anki (CSV)", data=csv_bytes,
        file_name=f"flashcards_{module}_all.txt", mime="text/plain",
        use_container_width=True,
        help="Tab-separated front/back — import into Anki via File → Import.",
    )


# ═══════════════════════════════════════════════════════════════════════════════
# TAB 2 — Spaced Repetition Review
# ═══════════════════════════════════════════════════════════════════════════════
with tab_review:
    # Rating constants  (SM-2 quality values)
    _RATINGS = {
        "😰 Again": (0, "#ef4444", "Didn't remember — see it again soon."),
        "😕 Hard":  (2, "#f59e0b", "Remembered with difficulty — shorter interval."),
        "🙂 Good":  (4, "#22c55e", "Remembered well — normal interval."),
        "😄 Easy":  (5, "#06b6d4", "Too easy — longer interval."),
    }

    # Load or refresh the review queue
    if REV_QUEUE_KEY not in st.session_state or st.session_state.get("_fc_rev_module") != module:
        due = container.registry.due_reviews(module)
        queue: list[dict] = []
        set_cache: dict[str, list] = {}
        for row in due:
            sid = row["set_id"]
            if sid not in set_cache:
                fset = container.registry.get_flashcard_set(sid)
                if fset:
                    set_cache[sid] = json.loads(fset["cards"])
                else:
                    set_cache[sid] = []
            cards_list = set_cache[sid]
            ci = row["card_index"]
            if 0 <= ci < len(cards_list):
                queue.append({"set_id": sid, "card_index": ci, "card": cards_list[ci]})
        st.session_state[REV_QUEUE_KEY]    = queue
        st.session_state[REV_IDX_KEY]      = 0
        st.session_state[REV_FLIPPED_KEY]  = False
        st.session_state[REV_DONE_KEY]     = 0
        st.session_state["_fc_rev_module"] = module

    queue: list[dict]  = st.session_state[REV_QUEUE_KEY]
    rev_idx: int       = st.session_state.get(REV_IDX_KEY, 0)
    rev_flipped: bool  = st.session_state.get(REV_FLIPPED_KEY, False)
    rev_done: int      = st.session_state.get(REV_DONE_KEY, 0)

    if not queue:
        st.success("🎉 All caught up! No cards due for review right now.")
        st.caption("Cards you've already reviewed will reappear based on how well you remembered them.")
        if not container.registry.list_flashcard_sets(module):
            st.info("Generate some flashcards first — they'll be automatically added to your review schedule.")
    elif rev_idx >= len(queue):
        # Session complete
        st.balloons()
        st.success(f"✅ Review session complete — **{rev_done}** card{'s' if rev_done != 1 else ''} reviewed!")
        next_due = container.registry.due_count(module)
        if next_due:
            st.caption(f"{next_due} more card{'s' if next_due != 1 else ''} still due — hit Restart to continue.")
        col_r, _ = st.columns([1, 2])
        if col_r.button("🔄 Restart session", use_container_width=True):
            _reset_review()
            st.rerun()
    else:
        rev_item = queue[rev_idx]
        rev_card = Flashcard.model_validate(rev_item["card"])
        remaining = len(queue) - rev_idx

        # Progress bar
        pct = rev_idx / len(queue)
        st.progress(pct, text=f"Card {rev_idx + 1} of {len(queue)} · {remaining} remaining")
        st.caption(f"📘 {module_title(module)} · topic: *{rev_card.topic}*")

        # Card
        with st.container(border=True):
            st.markdown(f"### {rev_card.front}")
            if rev_flipped:
                st.divider()
                st.markdown(rev_card.back)
                st.caption("How well did you remember this?")

        if not rev_flipped:
            if st.button("👁 Show answer", type="primary", use_container_width=True, key="rev_flip"):
                st.session_state[REV_FLIPPED_KEY] = True
                st.rerun()
        else:
            # Rating buttons
            cols = st.columns(len(_RATINGS))
            for col, (label, (quality, colour, tooltip)) in zip(cols, _RATINGS.items()):
                if col.button(label, use_container_width=True, help=tooltip, key=f"rate_{label}"):
                    container.registry.record_review(
                        rev_item["set_id"], rev_item["card_index"], quality
                    )
                    st.session_state[REV_IDX_KEY]     = rev_idx + 1
                    st.session_state[REV_FLIPPED_KEY] = False
                    st.session_state[REV_DONE_KEY]    = rev_done + 1
                    st.rerun()

            # Interval hint
            with st.expander("ℹ️ What do these ratings mean?"):
                for lbl, (_, colour, tip) in _RATINGS.items():
                    st.markdown(
                        f"<span style='color:{colour};font-weight:700'>{lbl}</span> — {tip}",
                        unsafe_allow_html=True,
                    )
