"""Shared fixtures: temp data dir, word-count tokenizer, stub embedder, fake LLM provider."""

import hashlib
from collections.abc import Iterator
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from study_bot.config import Settings, get_settings

FIXTURES = Path(__file__).parent / "fixtures"

# Cloud backends configured in a developer's real `.env`. Tests must never reach them.
_CLOUD_ENV_VARS = ("DATABASE_URL", "QDRANT_URL", "QDRANT_API_KEY")


@pytest.fixture(autouse=True)
def _no_cloud_backends(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Force local storage in every test, whatever `.env` says.

    Environment variables take precedence over `.env` in pydantic-settings, so blanking
    them keeps tests on SQLite/Chroma instead of the real Supabase/Qdrant. The cached
    `get_settings()` is cleared so no test sees settings loaded by another.
    """
    for name in _CLOUD_ENV_VARS:
        monkeypatch.setenv(name, "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


APP = str(Path(__file__).parents[1] / "src" / "study_bot" / "ui" / "app.py")
TEST_USER = {"user_id": "test-user", "username": "tester", "groq_api_key": "test-groq-key"}


def use_container(monkeypatch: pytest.MonkeyPatch, container: object) -> None:
    """Make every UI page use `container` (get_container is called with user kwargs)."""
    from study_bot.ui import layout

    monkeypatch.setattr(layout, "get_container", lambda *args, **kwargs: container)


def signed_in_app() -> AppTest:
    """The Streamlit app with a test user already signed in and a Groq key set."""
    at = AppTest.from_file(APP, default_timeout=30)
    for key, value in TEST_USER.items():
        at.session_state[key] = value
    return at


@pytest.fixture
def sample_pdf() -> Path:
    """Three-page lecture PDF with a repeated header and page-number footer."""
    return FIXTURES / "sample.pdf"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings pointing at an isolated temp data dir, ignoring any real `.env`."""
    return Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        gemini_api_key="test-key",
        chunk_size_tokens=40,
        chunk_overlap_tokens=10,
        min_relevance_score=0.3,  # suits StubEmbedder bag-of-words scores
    )


def word_count(text: str) -> int:
    """Cheap stand-in for the real tokenizer in unit tests."""
    return len(text.split())


class StubEmbedder:
    """Deterministic hashed bag-of-words embedder: texts sharing words get similar vectors."""

    dim = 64

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for word in text.lower().split():
            word = word.strip(".,!?:;\"'()[]")
            if word:
                vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % self.dim] += 1.0
        norm = sum(v * v for v in vec) ** 0.5 or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    def count_tokens(self, text: str) -> int:
        return word_count(text)


@pytest.fixture
def embedder() -> StubEmbedder:
    return StubEmbedder()


class FakeLLM:
    """LLMProvider stand-in: returns queued replies and records every call."""

    def __init__(self, replies: list[str] | None = None) -> None:
        self.replies = list(replies or ["ok [1]"])
        self.calls: list[dict] = []

    def generate(self, system, messages, *, task, json_schema=None, fast=False):
        from study_bot.models import LLMResponse

        self.calls.append(
            {
                "system": system,
                "messages": messages,
                "task": task,
                "schema": json_schema,
                "fast": fast,
            }
        )
        text = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return LLMResponse(text=text, model="fake")


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()
