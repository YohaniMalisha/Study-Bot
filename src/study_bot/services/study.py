"""Study features: summaries, exam notes, quiz generation, grading and flashcards."""

import json
import logging
import uuid

from study_bot.llm.base import LLMProvider, generate_json
from study_bot.llm.prompts import load_prompt, system_prompt
from study_bot.models import (
    FlashcardSchema,
    GradeResult,
    Message,
    QuizQuestion,
    QuizSchema,
)
from study_bot.retrieval.formatter import format_chunks_context
from study_bot.store.registry import Registry
from study_bot.store.vector_store import VectorStore, build_where

logger = logging.getLogger(__name__)

_SUMMARY_LIMIT = 30   # chunks fetched for a per-lecture summary
_EXAM_LIMIT = 60      # chunks fetched for whole-module exam notes
_QUIZ_LIMIT = 20      # chunks fetched for quiz generation
_FLASHCARD_LIMIT = 15 # chunks fetched for flashcard generation


def _notes_key(module: str, week: int | None, kind: str) -> str:
    return f"{module}:{week or ''}:{kind}"


def _flashcard_key(module: str, week: int | None) -> str:
    return f"{module}:{week or ''}:flashcards"


class StudyService:
    """Generates summaries, exam notes, quizzes and flashcards from the student's materials."""

    def __init__(self, store: VectorStore, llm: LLMProvider, registry: Registry) -> None:
        self._store = store
        self._llm = llm
        self._registry = registry

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _fetch_context(
        self, module: str, week: int | None, limit: int
    ) -> tuple[str, int]:
        """Fetch up to `limit` chunks and return (formatted context, chunk count)."""
        where = build_where(module=module, week=week)
        chunks = self._store.fetch(where=where, limit=limit)
        if not chunks:
            return "", 0
        return format_chunks_context(chunks), len(chunks)

    def _system(self, task: str) -> str:
        return f"{system_prompt(task)}\n\n{load_prompt(task)}"

    # ------------------------------------------------------------------
    # Summaries
    # ------------------------------------------------------------------

    def summarise(self, module: str, week: int | None = None, force: bool = False) -> str:
        """Return a structured summary of `module` (and optionally `week`), cached in SQLite."""
        key = _notes_key(module, week, "summary")
        if not force:
            cached = self._registry.get_notes(key)
            if cached:
                return cached
        context, count = self._fetch_context(module, week, _SUMMARY_LIMIT)
        if not context:
            return "No materials found for the selected module/week."
        prompt = f"{context}\n\nSummarise the material above."
        reply = self._llm.generate(
            system_prompt("summary"),
            [Message(role="user", content=prompt)],
            task="summary",
        )
        self._registry.set_notes(key, reply.text)
        logger.info("Summary generated for %s week=%s (%d chunks)", module, week, count)
        return reply.text

    # ------------------------------------------------------------------
    # Exam notes
    # ------------------------------------------------------------------

    def exam_notes(self, module: str, force: bool = False) -> str:
        """Return condensed exam revision notes for the whole module, cached."""
        key = _notes_key(module, None, "exam_notes")
        if not force:
            cached = self._registry.get_notes(key)
            if cached:
                return cached
        context, count = self._fetch_context(module, None, _EXAM_LIMIT)
        if not context:
            return "No materials found for the selected module."
        prompt = f"{context}\n\nWrite exam revision notes for all the material above."
        reply = self._llm.generate(
            system_prompt("exam_notes"),
            [Message(role="user", content=prompt)],
            task="exam_notes",
        )
        self._registry.set_notes(key, reply.text)
        logger.info("Exam notes generated for %s (%d chunks)", module, count)
        return reply.text

    # ------------------------------------------------------------------
    # Quiz generation and grading
    # ------------------------------------------------------------------

    def generate_quiz(
        self, module: str, week: int | None = None, n: int = 10
    ) -> tuple[str, list[QuizQuestion]]:
        """Generate `n` quiz questions and return (quiz_set_id, questions)."""
        context, _ = self._fetch_context(module, week, _QUIZ_LIMIT)
        if not context:
            return "", []
        prompt = f"{context}\n\nGenerate {n} quiz questions on the material above."
        result = generate_json(
            self._llm,
            system_prompt("quiz"),
            [Message(role="user", content=prompt)],
            QuizSchema,
            task="quiz_generate",
            fast=False,
        )
        questions = result.questions[:n]
        quiz_set_id = str(uuid.uuid4())
        self._registry.save_quiz_set(quiz_set_id, module, week, json.dumps(
            [q.model_dump() for q in questions]
        ))
        logger.info("Quiz generated: %d questions for %s week=%s", len(questions), module, week)
        return quiz_set_id, questions

    def grade_answer(
        self, question: QuizQuestion, student_answer: str
    ) -> GradeResult:
        """Grade one answer. Call save_attempt() afterwards to persist the result."""
        prompt = (
            f"Question: {question.question}\n\n"
            f"Expected answer: {question.answer}\n\n"
            f"Student's answer: {student_answer}"
        )
        return generate_json(
            self._llm,
            system_prompt("grade"),
            [Message(role="user", content=prompt)],
            GradeResult,
            task="quiz_grade",
            fast=False,
        )

    def save_attempt(
        self, quiz_set_id: str, question_idx: int, module: str, topic: str, verdict: str
    ) -> None:
        """Persist one graded attempt and update weak-topic counts."""
        self._registry.save_attempt(quiz_set_id, question_idx, module, topic, verdict)

    def weak_topics(self, module: str, limit: int = 5) -> list[dict]:
        """Return the most-missed topics for `module`."""
        return self._registry.weak_topics(module, limit)

    # ------------------------------------------------------------------
    # Flashcards
    # ------------------------------------------------------------------

    def generate_flashcards(
        self, module: str, week: int | None = None, force: bool = False
    ) -> list:
        """Return flashcards for the material, cached by (module, week)."""
        cache_key = _flashcard_key(module, week)
        if not force:
            cached_json = self._registry.get_notes(cache_key)
            if cached_json:
                try:
                    data = json.loads(cached_json)
                    from study_bot.models import Flashcard
                    return [Flashcard.model_validate(c) for c in data]
                except Exception:
                    logger.warning("Flashcard cache corrupted for %s; regenerating", cache_key)

        context, count = self._fetch_context(module, week, _FLASHCARD_LIMIT)
        if not context:
            return []
        prompt = f"{context}\n\nCreate flashcards for all key concepts in the material above."
        result = generate_json(
            self._llm,
            system_prompt("flashcards"),
            [Message(role="user", content=prompt)],
            FlashcardSchema,
            task="flashcard_generate",
            fast=False,
        )
        cards = result.cards
        self._registry.set_notes(cache_key, json.dumps([c.model_dump() for c in cards]))
        logger.info("Flashcards generated: %d cards for %s week=%s", len(cards), module, week)
        return cards
