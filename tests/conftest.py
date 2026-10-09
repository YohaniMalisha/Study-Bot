"""Shared fixtures: temp data dir, word-count tokenizer, stub embedder, fake LLM provider."""

import hashlib
from pathlib import Path

import pytest

from study_bot.config import Settings

FIXTURES = Path(__file__).parent / "fixtures"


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
