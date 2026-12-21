"""The login gate: nothing but the login page until a user is signed in."""

import pytest
from streamlit.testing.v1 import AppTest

from study_bot.config import Settings
from study_bot.container import Container
from tests.conftest import APP, StubEmbedder, signed_in_app, use_container


@pytest.fixture
def container(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Container:
    c = Container(settings=settings)
    c.embedder = StubEmbedder()
    use_container(monkeypatch, c)
    return c


def test_signed_out_user_sees_only_login_page(container: Container) -> None:
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    # None of the app is rendered: no chat box, no search toggles, no file uploader.
    assert not at.chat_input
    assert not at.toggle
    assert not at.get("file_uploader")


def test_signed_in_user_without_groq_key_sees_setup(container: Container) -> None:
    at = signed_in_app()
    at.session_state["groq_api_key"] = ""
    at.run()
    assert not at.exception
    assert not at.chat_input


def test_signed_in_user_reaches_chat(container: Container) -> None:
    at = signed_in_app().run()
    assert not at.exception, at.exception
    assert at.chat_input
