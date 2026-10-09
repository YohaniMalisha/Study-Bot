import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from study_bot.config import Settings
from study_bot.container import Container
from study_bot.llm.base import RateLimitError
from study_bot.ui import layout
from tests.conftest import FakeLLM, StubEmbedder

APP = str(Path(layout.__file__).parent / "app.py")


@pytest.fixture
def container(settings: Settings, sample_pdf: Path, monkeypatch: pytest.MonkeyPatch) -> Container:
    c = Container(settings)
    c.embedder = StubEmbedder()
    c.llm = FakeLLM(["It applies the chain rule layer by layer [1]."])
    target = settings.raw_dir / "deep-learning" / "week_03" / "lecture.pdf"
    target.parent.mkdir(parents=True)
    shutil.copy(sample_pdf, target)
    c.pipeline.ingest_file(target)
    monkeypatch.setattr(layout, "get_container", lambda: c)
    return c


def test_chat_shows_cited_answer_sources_and_usage(container: Container) -> None:
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert at.sidebar.selectbox[0].options == ["All modules", "deep-learning"]

    at.chat_input[0].set_value("backpropagation chain rule layer by layer").run()
    assert not at.exception
    assert "chain rule layer by layer [1]" in at.chat_message[1].markdown[0].value
    assert "Sources from your materials" in at.expander[0].label
    assert "Gemini today" in at.sidebar.caption[0].value


def test_rate_limit_shows_friendly_warning(container: Container) -> None:
    class Limited(FakeLLM):
        def generate(self, *args, **kwargs):
            raise RateLimitError("Gemini free-tier limit reached.")

    container.qa.llm = Limited()
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.chat_input[0].set_value("backpropagation chain rule").run()
    assert not at.exception
    assert "limit reached" in at.warning[0].value
    assert at.session_state.chat == []
