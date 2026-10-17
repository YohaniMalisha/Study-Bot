"""Tests for StudyService: summaries, exam notes, quiz generation, grading, flashcards."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from study_bot.models import (
    Flashcard,
    FlashcardSchema,
    GradeResult,
    MCQOption,
    QuizQuestion,
    QuizSchema,
)
from study_bot.services.study import StudyService
from study_bot.store.registry import Registry
from tests.conftest import FakeLLM


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def registry(tmp_path: Path) -> Registry:
    from study_bot.config import Settings

    s = Settings(_env_file=None, data_dir=tmp_path / "data", gemini_api_key="test")
    return Registry(s.db_path)


@pytest.fixture
def mock_store():
    """VectorStore stub that returns two fake chunks."""
    from study_bot.models import Chunk, DocumentMeta, DocType, Location

    meta = DocumentMeta(
        doc_id="d1",
        source_file="lecture1.pdf",
        module="ml",
        week=1,
        doc_type=DocType.SLIDES,
        file_hash="abc",
    )
    chunks = [
        Chunk(chunk_id=f"c{i}", text=f"Content chunk {i}.", chunk_index=i, location=Location(), doc=meta)
        for i in range(3)
    ]
    store = MagicMock()
    store.fetch.return_value = chunks
    return store


def _make_service(llm_replies: list[str], store, registry: Registry) -> StudyService:
    return StudyService(store=store, llm=FakeLLM(llm_replies), registry=registry)


# ---------------------------------------------------------------------------
# Summaries
# ---------------------------------------------------------------------------


def test_summarise_calls_llm(mock_store, registry):
    svc = _make_service(["## Overview\nTest summary [1]."], mock_store, registry)
    result = svc.summarise("ml", week=1)
    assert "## Overview" in result
    mock_store.fetch.assert_called_once()


def test_summarise_caches_result(mock_store, registry):
    svc = _make_service(["summary text"], mock_store, registry)
    svc.summarise("ml")
    # Second call — LLM queue is exhausted; should return cached value
    result = svc.summarise("ml")
    assert result == "summary text"
    assert mock_store.fetch.call_count == 1  # fetched only once


def test_summarise_force_regenerates(mock_store, registry):
    svc = _make_service(["first", "second"], mock_store, registry)
    svc.summarise("ml")
    result = svc.summarise("ml", force=True)
    assert result == "second"
    assert mock_store.fetch.call_count == 2


def test_summarise_no_chunks(registry):
    store = MagicMock()
    store.fetch.return_value = []
    svc = _make_service([], store, registry)
    result = svc.summarise("ml")
    assert "No materials" in result


# ---------------------------------------------------------------------------
# Exam notes
# ---------------------------------------------------------------------------


def test_exam_notes_calls_llm(mock_store, registry):
    svc = _make_service(["### Key definitions\nDef [1]."], mock_store, registry)
    result = svc.exam_notes("ml")
    assert "###" in result


def test_exam_notes_cached(mock_store, registry):
    svc = _make_service(["exam notes"], mock_store, registry)
    svc.exam_notes("ml")
    result = svc.exam_notes("ml")
    assert result == "exam notes"
    assert mock_store.fetch.call_count == 1


# ---------------------------------------------------------------------------
# Quiz generation
# ---------------------------------------------------------------------------

_MCQ = QuizQuestion(
    question_type="mcq",
    question="What is backpropagation?",
    options=[
        MCQOption(text="Chain rule application", correct=True),
        MCQOption(text="Forward pass", correct=False),
        MCQOption(text="Activation function", correct=False),
        MCQOption(text="Batch normalisation", correct=False),
    ],
    answer="Chain rule application",
    topic="backpropagation",
    difficulty="easy",
    source_ref=1,
)

_SA = QuizQuestion(
    question_type="short_answer",
    question="Define gradient descent.",
    answer="An optimisation algorithm that iteratively moves parameters in the direction of steepest descent.",
    hint="iterative",
    topic="gradient descent",
    difficulty="medium",
    source_ref=1,
)


def test_generate_quiz(mock_store, registry):
    schema_reply = json.dumps({"questions": [_MCQ.model_dump(), _SA.model_dump()]})
    svc = _make_service([schema_reply], mock_store, registry)
    quiz_id, questions = svc.generate_quiz("ml", week=1, n=2)
    assert quiz_id
    assert len(questions) == 2
    assert questions[0].question_type == "mcq"
    assert questions[1].question_type == "short_answer"


def test_generate_quiz_no_chunks(registry):
    store = MagicMock()
    store.fetch.return_value = []
    svc = _make_service([], store, registry)
    quiz_id, questions = svc.generate_quiz("ml")
    assert quiz_id == ""
    assert questions == []


# ---------------------------------------------------------------------------
# Grading
# ---------------------------------------------------------------------------


def test_grade_correct(mock_store, registry):
    reply = json.dumps({"verdict": "correct", "feedback": "Well done. Chain rule [1]."})
    svc = _make_service([reply], mock_store, registry)
    result = svc.grade_answer(_MCQ, "Chain rule application")
    assert result.verdict == "correct"
    assert "Chain rule" in result.feedback


def test_grade_incorrect(mock_store, registry):
    reply = json.dumps({"verdict": "incorrect", "feedback": "Backpropagation uses the chain rule [1], not forward pass."})
    svc = _make_service([reply], mock_store, registry)
    result = svc.grade_answer(_MCQ, "Forward pass")
    assert result.verdict == "incorrect"


def test_save_attempt_updates_weak_topics(mock_store, registry):
    reply = json.dumps({"verdict": "incorrect", "feedback": "wrong"})
    svc = _make_service([reply], mock_store, registry)
    # Need a saved quiz_set first
    schema_reply = json.dumps({"questions": [_MCQ.model_dump()]})
    svc2 = _make_service([schema_reply], mock_store, registry)
    quiz_id, _ = svc2.generate_quiz("ml", n=1)
    svc.save_attempt(quiz_id, 0, "ml", "backpropagation", "incorrect")
    weak = registry.weak_topics("ml")
    assert any(t["topic"] == "backpropagation" for t in weak)


# ---------------------------------------------------------------------------
# Flashcards
# ---------------------------------------------------------------------------

_CARDS = [
    Flashcard(front="What is a gradient?", back="Direction of steepest ascent.", topic="gradient", source_ref=1),
    Flashcard(front="Define epoch.", back="One pass through the training data.", topic="training", source_ref=1),
]


def test_generate_flashcards(mock_store, registry):
    reply = json.dumps({"cards": [c.model_dump() for c in _CARDS]})
    svc = _make_service([reply], mock_store, registry)
    cards = svc.generate_flashcards("ml")
    assert len(cards) == 2
    assert cards[0].front == "What is a gradient?"


def test_flashcards_cached(mock_store, registry):
    reply = json.dumps({"cards": [c.model_dump() for c in _CARDS]})
    svc = _make_service([reply], mock_store, registry)
    svc.generate_flashcards("ml")
    cards = svc.generate_flashcards("ml")  # second call — from cache
    assert len(cards) == 2
    assert mock_store.fetch.call_count == 1


def test_flashcards_force_regen(mock_store, registry):
    r1 = json.dumps({"cards": [_CARDS[0].model_dump()]})
    r2 = json.dumps({"cards": [c.model_dump() for c in _CARDS]})
    svc = _make_service([r1, r2], mock_store, registry)
    svc.generate_flashcards("ml")
    cards = svc.generate_flashcards("ml", force=True)
    assert len(cards) == 2
    assert mock_store.fetch.call_count == 2


def test_flashcards_no_chunks(registry):
    store = MagicMock()
    store.fetch.return_value = []
    svc = _make_service([], store, registry)
    cards = svc.generate_flashcards("ml")
    assert cards == []
