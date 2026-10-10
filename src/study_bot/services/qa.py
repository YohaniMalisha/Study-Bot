"""Question answering grounded in the student's materials, with numbered citations."""

import logging
import re
from enum import StrEnum

from study_bot.llm.base import LLMProvider
from study_bot.llm.prompts import load_prompt, system_prompt
from study_bot.models import Answer, Message
from study_bot.retrieval.formatter import format_context, to_source_refs
from study_bot.retrieval.retriever import Retriever, SearchFilters

logger = logging.getLogger(__name__)

NOT_COVERED_NOTICE = "Your materials don't seem to cover this."
GENERAL_LABEL = "**General knowledge (not from your materials):**"
SUGGESTIONS_MARKER = "[[FOLLOW-UPS]]"
_HISTORY_TURNS = 6  # previous messages sent for follow-up questions
_FOLLOW_UP_CONTEXT_CHARS = 1500  # how much of the previous answer joins the follow-up search
_MAX_SUGGESTIONS = 3
_CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
_LIST_PREFIX = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s*")


class FollowUp(StrEnum):
    """One-tap follow-up actions on the previous answer."""

    SIMPLER = "simpler"
    EXAMPLE = "example"
    DEEPER = "deeper"
    QUIZ = "quiz"


def follow_up_request(action: FollowUp) -> str:
    """The message sent to the LLM for a follow-up action."""
    return load_prompt(f"followup_{action.value}")


def cited_numbers(text: str, max_number: int) -> set[int]:
    """Citation numbers used in `text` ([1], [2][3] or [1, 2]) that refer to real sources."""
    found = {int(n) for group in _CITATION.findall(text) for n in group.split(",")}
    return {n for n in found if 1 <= n <= max_number}


def split_suggestions(text: str) -> tuple[str, list[str]]:
    """Separate the answer from the follow-up questions listed after the marker."""
    answer, marker, tail = text.partition(SUGGESTIONS_MARKER)
    if not marker:
        return text.strip(), []
    lines = (_LIST_PREFIX.sub("", line).strip() for line in tail.splitlines())
    return answer.strip(), [line for line in lines if line][:_MAX_SUGGESTIONS]


def retrieval_queries(question: str, history: list[Message]) -> list[str]:
    """The question alone, plus the question joined to the previous answer for follow-ups.

    A typed follow-up like "explain that more simply" has no topic words of its own, so
    searching with it alone finds nothing. Adding the previous answer, which is about the topic,
    fixes that; keeping the plain question too means a change of topic still finds its sources.
    """
    previous = _previous_answer(history)
    if not previous:
        return [question]
    return [question, f"{question}\n\n{previous}"]


def topic_queries(history: list[Message]) -> list[str]:
    """Search queries for a follow-up button: the previous question and answer only.

    The button's instruction text is generic ("explain simply, use an analogy…") and would
    match unrelated slides, so it is left out of the search.
    """
    previous = _previous_answer(history)
    last_question = next((m.content for m in reversed(history) if m.role == "user"), "")
    return [f"{last_question}\n\n{previous}".strip()] if previous else []


def _previous_answer(history: list[Message]) -> str | None:
    previous = next((m.content for m in reversed(history) if m.role == "assistant"), None)
    return previous[:_FOLLOW_UP_CONTEXT_CHARS] if previous else None


class QAService:
    """Retrieves relevant chunks and asks the LLM for a cited answer."""

    def __init__(self, retriever: Retriever, llm: LLMProvider) -> None:
        self.retriever = retriever
        self.llm = llm

    def ask(
        self,
        question: str,
        filters: SearchFilters | None = None,
        history: list[Message] | None = None,
    ) -> Answer:
        """Answer `question`. Falls back to a labelled general explanation if nothing relevant."""
        past = (history or [])[-_HISTORY_TURNS:]
        return self._answer(question, retrieval_queries(question, past), filters, past)

    def follow_up(
        self, action: FollowUp, filters: SearchFilters | None, history: list[Message]
    ) -> Answer:
        """Run a follow-up action (simpler, example, deeper, quiz) on the previous answer."""
        past = history[-_HISTORY_TURNS:]
        queries = topic_queries(past)
        if not queries:
            raise ValueError("A follow-up needs a previous answer")
        return self._answer(follow_up_request(action), queries, filters, past)

    def _answer(
        self,
        question: str,
        queries: list[str],
        filters: SearchFilters | None,
        past: list[Message],
    ) -> Answer:
        results = self.retriever.retrieve_many(queries, filters)

        if not results:
            logger.info("No chunk above threshold for: %s", question)
            reply = self.llm.generate(
                self._system("qa_general"),
                [*past, Message(role="user", content=question)],
                task="qa_general",
            )
            text, suggestions = split_suggestions(reply.text)
            text = f"{NOT_COVERED_NOTICE}\n\n{GENERAL_LABEL}\n\n{text}"
            return Answer(text=text, sources=[], grounded=False, suggestions=suggestions)

        prompt = f"{format_context(results)}\n\nQuestion: {question}"
        reply = self.llm.generate(
            self._system("qa"), [*past, Message(role="user", content=prompt)], task="qa"
        )
        text, suggestions = split_suggestions(reply.text)
        cited = cited_numbers(text, len(results))
        return Answer(
            text=text,
            sources=to_source_refs(results, cited),
            grounded=True,
            suggestions=suggestions,
        )

    @staticmethod
    def _system(task: str) -> str:
        return f"{system_prompt(task)}\n\n{load_prompt('suggestions')}"
