import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from study_bot.config import Settings
from study_bot.container import Container
from study_bot.llm.base import RateLimitError
from study_bot.models import WebSource
from study_bot.ui import layout
from tests.conftest import FakeLLM, StubEmbedder

APP = str(Path(layout.__file__).parent / "app.py")
QUESTION = "backpropagation chain rule layer by layer"
REPLY = (
    "It applies the chain rule layer by layer [1] and has history [W1]."
    "\n[[FOLLOW-UPS]]\nWhat is a gradient?"
)


class FakeWeb:
    notices: list[str] = []

    def __init__(self) -> None:
        self.queries: list[str] = []

    def search(self, query: str) -> list[WebSource]:
        self.queries.append(query)
        return [
            WebSource(
                kind="wikipedia",
                title="Backpropagation",
                url="https://en.wikipedia.org/wiki/Backpropagation",
                text="Backpropagation computes gradients.",
                provider="Wikipedia",
            )
        ]


@pytest.fixture
def container(settings: Settings, sample_pdf: Path, monkeypatch: pytest.MonkeyPatch) -> Container:
    c = Container(settings)
    c.embedder = StubEmbedder()
    c.llm = FakeLLM([REPLY])
    c.web = FakeWeb()
    target = settings.raw_dir / "deep-learning" / "week_03" / "lecture.pdf"
    target.parent.mkdir(parents=True)
    shutil.copy(sample_pdf, target)
    c.pipeline.ingest_file(target)
    monkeypatch.setattr(layout, "get_container", lambda: c)
    return c


def _app() -> AppTest:
    return AppTest.from_file(APP, default_timeout=30).run()


def _ask(at: AppTest, question: str = QUESTION) -> AppTest:
    at.chat_input[0].set_value(question).run()
    assert not at.exception, at.exception
    return at


def test_welcome_screen_shows_starters_and_module_filter(container: Container) -> None:
    at = _app()
    assert not at.exception
    assert any("What would you like to learn today?" in m.value for m in at.markdown)
    assert at.sidebar.selectbox[0].options == ["📚 All modules", "📘 Deep Learning"]
    starters = [b.label for b in at.button if b.label.startswith("What are the main topics")]
    assert starters == ["What are the main topics in Deep Learning?"]
    assert "Your chats will appear here." in [c.value for c in at.sidebar.caption]


def test_answer_with_sources_web_and_saved_chat(container: Container) -> None:
    at = _ask(_app())
    assert "chain rule layer by layer [1]" in at.chat_message[1].markdown[0].value
    labels = [e.label for e in at.expander]
    assert any(label.startswith("📚 Your materials · 1 cited") for label in labels)
    assert any(label.startswith("🌐 Web · 1 cited") for label in labels)
    assert container.web.queries == [QUESTION]
    assert container.llm.calls[-1]["task"] == "qa_web"

    [(group, [chat])] = container.chats.recent()
    assert group == "Today" and chat.title == QUESTION
    assert at.session_state.chat_id == chat.id
    assert at.query_params["chat"] in (chat.id, [chat.id])
    assert f"chat-{chat.id}" in {b.key for b in at.sidebar.button}


def test_web_toggle_off_skips_web(container: Container) -> None:
    at = _app()
    at.sidebar.toggle[0].set_value(False).run()
    _ask(at)
    assert container.web.queries == []
    assert container.llm.calls[-1]["task"] == "qa"


def test_saved_chat_reopens_after_restart(container: Container) -> None:
    _ask(_app())
    [(_, [chat])] = container.chats.recent()
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["chat"] = chat.id
    at.run()
    assert not at.exception
    assert at.chat_message[0].markdown[0].value == QUESTION
    assert "chain rule" in at.chat_message[1].markdown[0].value
    assert any(m.value == f"#### {QUESTION}" for m in at.markdown)


def test_new_chat_and_switching(container: Container) -> None:
    at = _ask(_app())
    first = at.session_state.chat_id
    at.sidebar.button[0].click().run()  # New chat
    assert at.session_state.chat_id is None and not at.chat_message
    _ask(at, "gradient descent learning rate")
    second = at.session_state.chat_id
    assert second != first and len(container.chats.store.list_chats()) == 2
    at.sidebar.button(key=f"chat-{first}").click().run()
    assert at.session_state.chat_id == first
    assert at.chat_message[0].markdown[0].value == QUESTION


def test_delete_chat(container: Container) -> None:
    at = _ask(_app())
    chat_id = at.session_state.chat_id
    delete = next(b for b in at.button if b.label == "Delete chat")
    delete.click().run()
    assert not at.exception
    assert container.chats.get(chat_id) is None and at.session_state.chat_id is None


def test_follow_up_button_continues_same_chat(container: Container) -> None:
    at = _ask(_app())
    chat_id = at.session_state.chat_id
    at.button(key="fu-1-simpler").click().run()
    assert not at.exception
    assert at.chat_message[2].markdown[0].value == "🧒 Explain simpler"
    sent = container.llm.calls[-1]["messages"]
    assert "more simply" in sent[-1].content and sent[0].content == QUESTION
    assert container.web.queries[-1] == QUESTION  # web searched for the topic, not the button
    assert at.session_state.chat_id == chat_id
    assert len(container.chats.turns(chat_id)) == 4
    assert "fu-3-simpler" in {b.key for b in at.button}


def test_suggestion_button_asks_that_question(container: Container) -> None:
    at = _ask(_app())
    at.button(key="sg-1-0").click().run()
    assert not at.exception
    assert at.chat_message[2].markdown[0].value == "What is a gradient?"
    assert container.llm.calls[-1]["messages"][-1].content.endswith("Question: What is a gradient?")


def test_rate_limit_shows_retry_and_saves_nothing(container: Container) -> None:
    class Limited(FakeLLM):
        def generate(self, *args, **kwargs):
            raise RateLimitError("Gemini free-tier limit reached.")

    container.qa.llm = Limited()
    at = _ask(_app())
    assert "limit reached" in at.warning[0].value
    assert at.chat_message[0].markdown[0].value == QUESTION  # question kept on screen
    assert container.chats.store.list_chats() == []

    container.qa.llm = FakeLLM([REPLY])
    next(b for b in at.button if b.label == "Try again").click().run()
    assert not at.exception and not at.warning
    assert len(container.chats.store.list_chats()) == 1
