"""Draft critique: retrieves relevant course material and gives structured feedback."""

import logging

from study_bot.llm.base import LLMProvider
from study_bot.llm.prompts import system_prompt
from study_bot.models import Answer, Message, SourceRef
from study_bot.retrieval.formatter import format_context, to_source_refs
from study_bot.retrieval.retriever import Retriever, SearchFilters
from study_bot.services.qa import cited_numbers

logger = logging.getLogger(__name__)

# How many characters of the draft to use as the retrieval query.
# The full draft can be very long; the opening + topic sentences are usually enough.
_QUERY_CHARS = 800
_TOP_K_CRITIQUE = 12  # retrieve more chunks than QA for broader coverage


def _draft_query(draft: str) -> str:
    """First _QUERY_CHARS characters of the draft, used as the retrieval query."""
    return draft[:_QUERY_CHARS].strip()


class CritiqueService:
    """Retrieves relevant material and critiques a student draft against it."""

    def __init__(self, retriever: Retriever, llm: LLMProvider) -> None:
        self._retriever = retriever
        self._llm = llm

    def critique(self, draft: str, filters: SearchFilters | None = None) -> Answer:
        """Return structured critique feedback with source citations.

        Retrieves the most relevant chunks for the draft topic, then asks the
        LLM to give feedback: gaps, unsupported claims, missing concepts,
        structure notes and which sources to check.  Never rewrites the draft.
        """
        if not draft.strip():
            return Answer(text="Please provide a draft to critique.", sources=[], grounded=False)

        # Use a higher k for critique — we want broad coverage, not just the
        # single most relevant passage.
        saved_k = self._retriever.top_k
        self._retriever.top_k = _TOP_K_CRITIQUE
        try:
            results = self._retriever.retrieve(_draft_query(draft), filters)
        finally:
            self._retriever.top_k = saved_k

        if not results:
            return Answer(
                text=(
                    "Your materials don't seem to cover this topic, so a grounded critique "
                    "isn't possible. Check that you've ingested the relevant module's files "
                    "and that the module filter is set correctly."
                ),
                sources=[],
                grounded=False,
            )

        context = format_context(results)
        prompt = f"{context}\n\n<draft>\n{draft}\n</draft>\n\nCritique the draft above."
        reply = self._llm.generate(
            system_prompt("critique"),
            [Message(role="user", content=prompt)],
            task="critique",
        )
        cited = cited_numbers(reply.text, len(results))
        sources = to_source_refs(results, cited)
        logger.info("Critique complete: %d sources retrieved, %d cited", len(results), len(cited))
        return Answer(text=reply.text, sources=sources, grounded=True)
