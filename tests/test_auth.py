from pathlib import Path

import pytest
from pydantic import SecretStr
from streamlit.testing.v1 import AppTest

from study_bot.config import Settings
from study_bot.container import Container
from study_bot.ui import auth, layout
from tests.conftest import StubEmbedder

APP = str(Path(layout.__file__).parent / "app.py")


def _container(settings: Settings, password: str, monkeypatch: pytest.MonkeyPatch) -> Container:
    c = Container(settings.model_copy(update={"app_password": SecretStr(password)}))
    c.embedder = StubEmbedder()
    monkeypatch.setattr(layout, "get_container", lambda: c)
    monkeypatch.setattr(auth, "_FAIL_DELAY_SECONDS", 0)
    return c


def test_check_password() -> None:
    assert auth.check_password("s3cret", "s3cret")
    assert not auth.check_password("s3cre", "s3cret")
    assert auth.check_password("päss", "päss")  # non-ASCII works


def test_no_password_means_no_gate(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    _container(settings, "", monkeypatch)
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception and not at.text_input and at.chat_input


def test_gate_blocks_until_correct(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    _container(settings, "s3cret", monkeypatch)
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.chat_input  # nothing else rendered

    at.text_input[0].input("wrong")
    at.button[0].click().run()
    assert "Wrong password." in at.error[0].value and not at.chat_input

    at.text_input[0].input("s3cret")
    at.button[0].click().run()
    assert not at.exception and at.chat_input and at.session_state.authenticated
