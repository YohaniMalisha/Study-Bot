"""Question answering grounded in the student's materials, with numbered citations."""

import logging
import re
from enum import StrEnum

from study_bot.explore.query import search_terms
from study_bot.explore.web import WebSearcher
from study_bot.llm.base import LLMProvider
from study_bot.llm.prompts import load_prompt, system_prompt
from study_bot.models import Answer, Message, WebSource
from study_bot.retrieval.formatter import (
    format_context,
    format_web_context,
    to_source_refs,
    to_web_refs,
)
from study_bot.retrieval.retriever import Retriever, SearchFilters

logger = logging.getLogger(__name__)

NOT_COVERED_NOTICE = "_ℹ️ Not found in your notes — answering from general knowledge._"
SUGGESTIONS_MARKER = "[[FOLLOW-UPS]]"
_HISTORY_TURNS = 6  # previous messages sent for follow-up questions
_FOLLOW_UP_CONTEXT_CHARS = 1500  # how much of the previous answer joins the follow-up search
_MAX_SUGGESTIONS = 3
_CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
_WEB_CITATION = re.compile(r"\[W(\d+)\]")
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


def cited_web_numbers(text: str, max_number: int) -> set[int]:
    """W-numbers cited in `text` ([W1], [W2]) that refer to real web sources."""
    found = {int(n) for n in _WEB_CITATION.findall(text)}
    return {n for n in found if 1 <= n <= max_number}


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
    return [f"{last_topic_question(history)}\n\n{previous}".strip()] if previous else []


def last_topic_question(history: list[Message]) -> str:
    """The student's most recent own question, skipping follow-up button instructions."""
    instructions = {follow_up_request(action) for action in FollowUp}
    return next(
        (
            m.content
            for m in reversed(history)
            if m.role == "user" and m.content not in instructions
        ),
        "",
    )


def _previous_answer(history: list[Message]) -> str | None:
    previous = next((m.content for m in reversed(history) if m.role == "assistant"), None)
    return previous[:_FOLLOW_UP_CONTEXT_CHARS] if previous else None


class QAService:
    """Retrieves relevant chunks (and optionally web sources); asks the LLM for a cited answer."""

    def __init__(
        self, retriever: Retriever, llm: LLMProvider, web: WebSearcher | None = None
    ) -> None:
        self.retriever = retriever
        self.llm = llm
        self.web = web

    def ask(
        self,
        question: str,
        filters: SearchFilters | None = None,
        history: list[Message] | None = None,
        include_web: bool = False,
        search_notes: bool = True,
    ) -> Answer:
        """Answer `question`. Falls back to a labelled general explanation if nothing relevant."""
        past = (history or [])[-_HISTORY_TURNS:]
        web_query = question
        if len(search_terms(question)) < 2:  # vague follow-up: search the web for the topic
            web_query = f"{last_topic_question(past)} {question}".strip()
        queries = retrieval_queries(question, past) if search_notes else []
        return self._answer(
            question, queries, filters if search_notes else None,
            past, web_query if include_web else None,
        )

    def socratic_ask(
        self,
        question: str,
        filters: SearchFilters | None = None,
        history: list[Message] | None = None,
    ) -> Answer:
        """Answer with guiding questions instead of direct answers (Socratic mode)."""
        past = (history or [])[-_HISTORY_TURNS:]
        queries = retrieval_queries(question, past)
        results = self.retriever.retrieve_many(queries, filters)

        if not results:
            reply = self.llm.generate(
                load_prompt("socratic"),
                [*past, Message(role="user", content=question)],
                task="socratic",
            )
            return Answer(text=reply.text, sources=[], grounded=False, suggestions=[])

        prompt = f"{format_context(results)}\n\nQuestion: {question}"
        reply = self.llm.generate(
            load_prompt("socratic"),
            [*past, Message(role="user", content=prompt)],
            task="socratic",
        )
        return Answer(
            text=reply.text,
            sources=to_source_refs(results, set(range(1, len(results) + 1))),
            grounded=True,
            suggestions=[],
        )

    def follow_up(
        self,
        action: FollowUp,
        filters: SearchFilters | None,
        history: list[Message],
        include_web: bool = False,
    ) -> Answer:
        """Run a follow-up action (simpler, example, deeper, quiz) on the previous answer."""
        past = history[-_HISTORY_TURNS:]
        queries = topic_queries(past)
        if not queries:
            raise ValueError("A follow-up needs a previous answer")
        web_query = last_topic_question(past) if include_web else None
        return self._answer(follow_up_request(action), queries, filters, past, web_query or None)

    def _answer(
        self,
        question: str,
        queries: list[str],
        filters: SearchFilters | None,
        past: list[Message],
        web_query: str | None,
    ) -> Answer:
        results = self.retriever.retrieve_many(queries, filters)
        web = self._search_web(web_query) if web_query else []

        if not results and not web:
            logger.info("No chunk above threshold for: %s", question)
            reply = self.llm.generate(
                self._system("qa_general"),
                [*past, Message(role="user", content=question)],
                task="qa_general",
            )
            text, suggestions = split_suggestions(reply.text)
            text = f"{NOT_COVERED_NOTICE}\n\n{text}"
            return Answer(text=text, sources=[], grounded=False, suggestions=suggestions)

        blocks = []
        if results:
            blocks.append(format_context(results))
        if web:
            blocks.append(format_web_context(web))
        prompt = "\n\n".join([*blocks, f"Question: {question}"])
        task = "qa_web" if web else "qa"
        reply = self.llm.generate(
            self._system(task), [*past, Message(role="user", content=prompt)], task=task
        )
        text, suggestions = split_suggestions(reply.text)
        if not results:
            text = f"{NOT_COVERED_NOTICE}\n\n{text}"
        return Answer(
            text=text,
            sources=to_source_refs(results, cited_numbers(text, len(results))),
            web_sources=to_web_refs(web, cited_web_numbers(text, len(web))),
            grounded=bool(results),
            suggestions=suggestions,
        )

    def _search_web(self, query: str) -> list[WebSource]:
        if self.web is None:
            return []
        try:
            return self.web.search(query)
        except Exception:  # web search is a bonus; never fail the answer because of it
            logger.exception("Web search failed")
            return []

    @staticmethod
    def _system(task: str) -> str:
        return f"{system_prompt(task)}\n\n{load_prompt('suggestions')}"
