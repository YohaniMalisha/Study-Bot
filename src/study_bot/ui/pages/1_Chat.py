"""Chat with your materials: cited answers with expandable sources."""

import streamlit as st

from study_bot.llm.base import LLMError, RateLimitError
from study_bot.models import Message
from study_bot.ui.layout import get_container, render_sources, sidebar_filters

st.title("💬 Chat")

filters = sidebar_filters()
if st.sidebar.button("Clear chat", width="stretch"):
    st.session_state.chat = []

chat: list[dict] = st.session_state.setdefault("chat", [])

if not chat:
    st.caption(
        "Ask about your course materials. Answers cite your files; "
        "anything not from your materials is labelled."
    )

for turn in chat:
    with st.chat_message(turn["role"]):
        st.markdown(turn["content"])
        render_sources(turn.get("sources", []))

if question := st.chat_input("Ask a question…"):
    with st.chat_message("user"):
        st.markdown(question)
    history = [Message(role=t["role"], content=t["content"]) for t in chat]
    chat.append({"role": "user", "content": question})

    with st.chat_message("assistant"):
        try:
            with st.spinner("Searching your materials…"):
                answer = get_container().qa.ask(question, filters, history)
        except RateLimitError as exc:
            chat.pop()  # keep history free of unanswered questions
            st.warning(f"⏳ {exc}")
        except LLMError as exc:
            chat.pop()
            st.error(str(exc))
        else:
            st.markdown(answer.text)
            render_sources(answer.sources)
            chat.append({"role": "assistant", "content": answer.text, "sources": answer.sources})
