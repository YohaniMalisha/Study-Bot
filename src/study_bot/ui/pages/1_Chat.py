"""Chat with your materials (and optionally the web): cited answers, saved chats, follow-ups."""

import streamlit as st

from study_bot.llm.base import LLMError, RateLimitError
from study_bot.models import ChatTurn, Message
from study_bot.services.chats import starter_questions
from study_bot.services.qa import FollowUp, follow_up_request
from study_bot.ui.layout import (
    current_chat_id,
    get_container,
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

container = get_container()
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
filters, include_web = sidebar_settings()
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


def _render_welcome() -> None:
    """Empty-chat screen with example questions from the library."""
    st.markdown("## 👋 What would you like to learn today?")
    st.caption(
        "Answers come from your lecture slides, cited like **[1]**. "
        "With 🌐 web sources on, Wikipedia and papers are added and cited like **[W1]**."
    )
    documents = container.registry.list_documents()
    if not documents:
        st.info(
            "No materials yet. Put PDFs in `data\\raw\\<module>\\` and run "
            "`uv run study-bot ingest data\\raw`, then refresh this page."
        )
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
        try:
            with st.spinner(f"Searching {where}…"):
                if request.get("action"):
                    answer = container.qa.follow_up(
                        request["action"], filters, history, include_web
                    )
                else:
                    answer = container.qa.ask(request["content"], filters, history, include_web)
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


typed = st.chat_input("Ask anything about your modules…")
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
