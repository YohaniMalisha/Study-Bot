"""Shared fixtures: temp data dir, word-count tokenizer, stub embedder, fake LLM provider."""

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
    )


def word_count(text: str) -> int:
    """Cheap stand-in for the real tokenizer in unit tests."""
    return len(text.split())
