"""Chat with your materials (and optionally the web): cited answers, saved chats, follow-ups."""

import streamlit as st

from study_bot.llm.base import LLMError, RateLimitError
from study_bot.models import ChatTurn, Message
from study_bot.services.chats import starter_questions
from study_bot.services.qa import FollowUp, follow_up_request
from study_bot.ui.layout import (
    current_chat_id,
    get_user_container,
    open_chat,
    render_sources,
    render_web_sources,
    sidebar_history,
    sidebar_settings,
)

USER_AVATAR = ":material/person:"
BOT_AVATAR = ":material/school:"
FOLLOW_UP_LABELS = {
    FollowUp.SIMPLER: "🧒 Explain simpler",
    FollowUp.EXAMPLE: "💡 Give an example",
    FollowUp.DEEPER: "🔍 Go deeper",
    FollowUp.QUIZ: "❓ Quiz me on this",
}

container = get_user_container()
chat_id = current_chat_id()

# --- Sidebar ---
st.sidebar.button(
    "New chat",
    icon=":material/edit_square:",
    type="primary",
    width="stretch",
    on_click=open_chat,
    args=(None,),
)
filters, include_web, socratic, search_notes = sidebar_settings()

st.sidebar.divider()
sidebar_history(chat_id)

turns = container.chats.turns(chat_id)
if chat_id and not turns:  # deleted or unknown chat in the URL
    open_chat(None)
    chat_id = None


def _queue(display: str, content: str, action: FollowUp | None = None) -> None:
    """Button callback: ask this on the next run."""
    st.session_state.pending = {"display": display, "content": content, "action": action}
    st.session_state.pop("failed", None)


def _retry() -> None:
    failed = st.session_state.pop("failed")
    st.session_state.pending = failed["request"]


def _delete_chat(target: str) -> None:
    container.chats.delete(target)
    open_chat(None)


def _rename_chat(target: str) -> None:
    container.chats.rename(target, st.session_state.get(f"rename-{target}", ""))


def _render_header() -> None:
    """Chat title with a ⋯ menu to rename or delete."""
    summary = container.chats.get(chat_id) if chat_id else None
    if summary is None:
        return
    title_col, menu_col = st.columns([0.88, 0.12], vertical_alignment="center")
    title_col.markdown(f"#### {summary.title}")
    with menu_col.popover("", icon=":material/more_horiz:", help="Chat options"):
        st.text_input("Rename", value=summary.title, key=f"rename-{chat_id}")
        st.button("Save name", on_click=_rename_chat, args=(chat_id,), width="stretch")
        st.button(
            "Delete chat",
            icon=":material/delete:",
            on_click=_delete_chat,
            args=(chat_id,),
            width="stretch",
        )


def _render_onboarding() -> None:
    """First-run setup guide shown when the user has no materials yet."""
    st.html("""
    <style>
    .ob-wrap{max-width:660px;margin:2rem auto 0;padding:0 .5rem}
    .ob-hero{text-align:center;margin-bottom:2rem}
    .ob-icon{font-size:2.6rem;margin-bottom:.75rem}
    .ob-title{
      font-size:1.8rem;font-weight:800;letter-spacing:-.03em;
      background:linear-gradient(135deg,#a78bfa 0%,#38bdf8 100%);
      -webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;
      margin:0 0 .5rem;
    }
    .ob-sub{font-size:.92rem;color:#8b90a8;line-height:1.6;max-width:480px;margin:0 auto}
    .ob-steps{display:flex;flex-direction:column;gap:.75rem;margin-bottom:1.5rem}
    .ob-step{
      display:flex;align-items:flex-start;gap:1rem;
      background:rgba(22,23,34,.85);
      border:1px solid rgba(167,139,250,.14);
      border-radius:14px;padding:1rem 1.2rem;
    }
    .ob-step-num{
      flex-shrink:0;width:32px;height:32px;border-radius:50%;
      background:linear-gradient(135deg,#7c3aed,#0ea5e9);
      color:#fff;font-weight:700;font-size:.85rem;
      display:flex;align-items:center;justify-content:center;
    }
    .ob-step-body{flex:1}
    .ob-step-title{font-weight:700;font-size:.95rem;color:#e2e2ef;margin:0 0 .2rem}
    .ob-step-desc{font-size:.8rem;color:#8b90a8;margin:0;line-height:1.5}
    .ob-step-badge{
      font-size:.68rem;font-weight:600;padding:.15rem .5rem;border-radius:99px;
      background:rgba(167,139,250,.12);color:#a78bfa;border:1px solid rgba(167,139,250,.2);
      margin-left:.5rem;vertical-align:middle;
    }
    </style>
    <div class="ob-wrap">
      <div class="ob-hero">
        <div class="ob-icon">🎓</div>
        <p class="ob-title">Welcome to Study Hunter</p>
        <p class="ob-sub">
          Your AI study companion — upload your course materials once,
          then chat, quiz, review flashcards, and track your progress.
          Works for <b>any subject</b>.
        </p>
      </div>
      <div class="ob-steps">
        <div class="ob-step">
          <div class="ob-step-num">1</div>
          <div class="ob-step-body">
            <p class="ob-step-title">📁 Upload your materials <span class="ob-step-badge">Start here</span></p>
            <p class="ob-step-desc">PDFs, lecture slides, Word docs, text files — even MP4 recordings.
            Click <b>Files</b> in the sidebar and upload anything from your course.</p>
          </div>
        </div>
        <div class="ob-step">
          <div class="ob-step-num">2</div>
          <div class="ob-step-body">
            <p class="ob-step-title">💬 Come back and ask anything</p>
            <p class="ob-step-desc">Once your files are uploaded, return here and start chatting.
            Every answer is cited directly from your materials — no hallucinations, no guessing.</p>
          </div>
        </div>
        <div class="ob-step">
          <div class="ob-step-num">3</div>
          <div class="ob-step-body">
            <p class="ob-step-title">🧠 Test yourself</p>
            <p class="ob-step-desc">Use <b>Quiz</b> to generate MCQ and short-answer questions, and
            <b>Flashcards</b> with spaced repetition to lock in what you've learned.</p>
          </div>
        </div>
        <div class="ob-step">
          <div class="ob-step-num">4</div>
          <div class="ob-step-body">
            <p class="ob-step-title">📊 Track your progress</p>
            <p class="ob-step-desc">The <b>Progress</b> page shows your study streak, quiz scores,
            weak topics, and exam countdown — all in one place.</p>
          </div>
        </div>
      </div>
    </div>
    """)
    _, btn_col, _ = st.columns([1, 2, 1])
    btn_col.page_link("pages/2_Files.py", label="📁 Upload my first file →", use_container_width=True)


def _render_welcome() -> None:
    """Empty-chat screen with example questions from the library."""
    st.html("""
    <style>
    .sb-welcome{text-align:center;padding:2rem 1rem 1.2rem}
    .sb-welcome-icon{
      font-size:2.2rem;line-height:1;display:inline-flex;align-items:center;
      justify-content:center;width:56px;height:56px;
      background:linear-gradient(135deg,rgba(124,58,237,.15),rgba(6,182,212,.12));
      border:1px solid rgba(124,58,237,.25);border-radius:16px;
      margin-bottom:.9rem;
    }
    .sb-welcome-title{
      font-size:1.45rem;font-weight:700;letter-spacing:-.02em;
      background:linear-gradient(135deg,#a78bfa 0%,#38bdf8 100%);
      -webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;
      margin:0 0 .35rem;
    }
    .sb-welcome-sub{font-size:.86rem;color:#8b90a8;margin:0;line-height:1.55;max-width:460px;margin-inline:auto}
    </style>
    <div class="sb-welcome">
      <div class="sb-welcome-icon">🎓</div>
      <p class="sb-welcome-title">What do you want to learn today?</p>
      <p class="sb-welcome-sub">
        Ask anything — answers are cited directly from your uploaded materials.
        Enable <b>Web sources</b> in the sidebar to also search Wikipedia and papers.
      </p>
    </div>
    """)
    documents = container.registry.list_documents()
    if not documents:
        _render_onboarding()
        return
    starters = starter_questions(documents)
    for row in (starters[:2], starters[2:4]):
        if not row:
            continue
        for col, question in zip(st.columns(2), row, strict=False):
            col.button(
                question,
                icon=":material/lightbulb:",
                width="stretch",
                on_click=_queue,
                args=(question, question),
            )


def _render_follow_ups(turn: ChatTurn, index: int) -> None:
    """Follow-up action buttons (2 x 2, stacks on phones) and suggested questions."""
    actions = list(FOLLOW_UP_LABELS.items())
    for row in (actions[:2], actions[2:]):
        for col, (action, label) in zip(st.columns(2), row, strict=True):
            col.button(
                label,
                key=f"fu-{index}-{action}",
                width="stretch",
                on_click=_queue,
                args=(label, follow_up_request(action), action),
            )
    if turn.suggestions:
        st.caption("You could also ask")
        for n, question in enumerate(turn.suggestions):
            st.button(
                question,
                key=f"sg-{index}-{n}",
                icon=":material/arrow_forward:",
                type="tertiary",
                on_click=_queue,
                args=(question, question),
            )


def _render_turn(turn: ChatTurn, index: int, is_last: bool, busy: bool) -> None:
    avatar = USER_AVATAR if turn.role == "user" else BOT_AVATAR
    with st.chat_message(turn.role, avatar=avatar):
        st.markdown(turn.display)
        render_sources(turn.sources)
        render_web_sources(turn.web_sources)
        if turn.role == "assistant" and is_last and not busy:
            _render_follow_ups(turn, index)


def _render_failed(failed: dict) -> None:
    """The question that couldn't be answered, with a retry button."""
    with st.chat_message("user", avatar=USER_AVATAR):
        st.markdown(failed["request"]["display"])
    with st.chat_message("assistant", avatar=BOT_AVATAR):
        (st.warning if failed["rate_limited"] else st.error)(failed["error"])
        st.button("Try again", icon=":material/refresh:", on_click=_retry)


def _answer(request: dict) -> None:
    """Show the question, get the answer, save both, and redraw."""
    with st.chat_message("user", avatar=USER_AVATAR):
        st.markdown(request["display"])
    history = [Message(role=t.role, content=t.content) for t in turns]
    with st.chat_message("assistant", avatar=BOT_AVATAR):
        where = "your materials and the web" if include_web else "your materials"
        spinner_text = "Preparing Socratic questions…" if socratic else f"Searching {where}…"
        try:
            with st.spinner(spinner_text):
                if request.get("action"):
                    answer = container.qa.follow_up(
                        request["action"], filters, history, include_web
                    )
                elif socratic:
                    answer = container.qa.socratic_ask(request["content"], filters, history)
                else:
                    answer = container.qa.ask(request["content"], filters, history, include_web, search_notes)
        except LLMError as exc:
            rate_limited = isinstance(exc, RateLimitError)
            message = f"⏳ {exc}" if rate_limited else str(exc)
            st.session_state.failed = {
                "request": request,
                "error": message,
                "rate_limited": rate_limited,
            }
            st.rerun()
    new_id = container.chats.save_exchange(chat_id, request["content"], request["display"], answer)
    open_chat(new_id)
    st.rerun()  # redraw so the sidebar lists the chat and the answer gets its buttons


typed = st.chat_input("Ask anything — your modules, general AI topics, or anything else…")
request = (
    {"display": typed, "content": typed, "action": None}
    if typed
    else st.session_state.pop("pending", None)
)
failed = None if request else st.session_state.get("failed")

_render_header()
if not turns and not request and not failed:
    _render_welcome()
for i, turn in enumerate(turns):
    _render_turn(turn, i, is_last=i == len(turns) - 1, busy=bool(request or failed))
if failed:
    _render_failed(failed)
if request:
    st.session_state.pop("failed", None)
    _answer(request)
