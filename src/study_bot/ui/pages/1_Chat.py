"""Chat with your materials: cited answers, expandable sources and one-tap follow-ups."""

import streamlit as st

from study_bot.llm.base import LLMError, RateLimitError
from study_bot.models import Message
from study_bot.services.qa import FollowUp, follow_up_request
from study_bot.ui.layout import get_container, render_sources, sidebar_filters

FOLLOW_UP_LABELS = {
    FollowUp.SIMPLER: "🧒 Explain simpler",
    FollowUp.EXAMPLE: "💡 Give an example",
    FollowUp.DEEPER: "🔍 Go deeper",
    FollowUp.QUIZ: "❓ Quiz me on this",
}

st.title("💬 Chat")

filters = sidebar_filters()
if st.sidebar.button("Clear chat", width="stretch"):
    st.session_state.chat = []

# Each turn: role, content (sent to the LLM), display (shown), sources, suggestions.
chat: list[dict] = st.session_state.setdefault("chat", [])


def _queue(display: str, content: str, action: FollowUp | None = None) -> None:
    """Button callback: ask this on the next run."""
    st.session_state.pending = {"display": display, "content": content, "action": action}


def _render_follow_ups(turn: dict, index: int) -> None:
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
    if turn.get("suggestions"):
        st.caption("You could also ask:")
        for n, question in enumerate(turn["suggestions"]):
            st.button(
                f"➜ {question}",
                key=f"sg-{index}-{n}",
                width="stretch",
                on_click=_queue,
                args=(question, question),
            )


def _answer(request: dict) -> None:
    """Show the question, call the QA service and store the reply."""
    with st.chat_message("user"):
        st.markdown(request["display"])
    history = [Message(role=t["role"], content=t["content"]) for t in chat]

    with st.chat_message("assistant"):
        try:
            with st.spinner("Searching your materials…"):
                qa = get_container().qa
                action = request.get("action")
                if action:
                    answer = qa.follow_up(action, filters, history)
                else:
                    answer = qa.ask(request["content"], filters, history)
        except RateLimitError as exc:
            st.warning(f"⏳ {exc}")
            return
        except LLMError as exc:
            st.error(str(exc))
            return
    chat.append({"role": "user", "content": request["content"], "display": request["display"]})
    chat.append(
        {
            "role": "assistant",
            "content": answer.text,
            "display": answer.text,
            "sources": answer.sources,
            "suggestions": answer.suggestions,
        }
    )
    st.rerun()  # redraw the history so the new answer gets its follow-up buttons


typed = st.chat_input("Ask a question…")
request = {"display": typed, "content": typed} if typed else st.session_state.pop("pending", None)

if not chat and not request:
    st.caption(
        "Ask about your course materials. Answers cite your files; "
        "anything not from your materials is labelled."
    )

for i, turn in enumerate(chat):
    with st.chat_message(turn["role"]):
        st.markdown(turn.get("display", turn["content"]))
        render_sources(turn.get("sources", []))
        if turn["role"] == "assistant" and i == len(chat) - 1 and not request:
            _render_follow_ups(turn, i)

if request:
    _answer(request)
