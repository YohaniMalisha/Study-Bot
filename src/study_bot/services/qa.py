"""Question answering grounded in the student's materials, with numbered citations."""

import logging
import re

from study_bot.llm.base import LLMProvider
from study_bot.llm.prompts import system_prompt
from study_bot.models import Answer, Message
from study_bot.retrieval.formatter import format_context, to_source_refs
from study_bot.retrieval.retriever import Retriever, SearchFilters

logger = logging.getLogger(__name__)

NOT_COVERED_NOTICE = "Your materials don't seem to cover this."
GENERAL_LABEL = "**General knowledge (not from your materials):**"
_HISTORY_TURNS = 6  # previous messages sent for follow-up questions
_CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


def cited_numbers(text: str, max_number: int) -> set[int]:
    """Citation numbers used in `text` ([1], [2][3] or [1, 2]) that refer to real sources."""
    found = {int(n) for group in _CITATION.findall(text) for n in group.split(",")}
    return {n for n in found if 1 <= n <= max_number}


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
        results = self.retriever.retrieve(question, filters)
        past = (history or [])[-_HISTORY_TURNS:]

        if not results:
            logger.info("No chunk above threshold for: %s", question)
            reply = self.llm.generate(
                system_prompt("qa_general"),
                [*past, Message(role="user", content=question)],
                task="qa_general",
            )
            text = f"{NOT_COVERED_NOTICE}\n\n{GENERAL_LABEL}\n\n{reply.text}"
            return Answer(text=text, sources=[], grounded=False)

        prompt = f"{format_context(results)}\n\nQuestion: {question}"
        reply = self.llm.generate(
            system_prompt("qa"), [*past, Message(role="user", content=prompt)], task="qa"
        )
        cited = cited_numbers(reply.text, len(results))
        return Answer(text=reply.text, sources=to_source_refs(results, cited), grounded=True)
