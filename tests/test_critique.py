"""Tests for CritiqueService."""

import pytest

from study_bot.models import Chunk, DocumentMeta, DocType, Location, RetrievedChunk
from study_bot.retrieval.retriever import Retriever, SearchFilters
from study_bot.services.critique import CritiqueService
from tests.conftest import FakeLLM, StubEmbedder


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_chunk(text: str, idx: int = 0) -> RetrievedChunk:
    meta = DocumentMeta(
        doc_id="d1",
        source_file="lecture1.pdf",
        module="ml",
        week=1,
        doc_type=DocType.SLIDES,
        file_hash="abc",
    )
    chunk = Chunk(
        chunk_id=f"c{idx}",
        text=text,
        chunk_index=idx,
        location=Location(page=idx + 1),
        doc=meta,
    )
    return RetrievedChunk(chunk=chunk, score=0.85)


def _make_retriever(chunks: list[RetrievedChunk], settings) -> Retriever:
    from unittest.mock import MagicMock
    from study_bot.store.vector_store import VectorStore

    embedder = StubEmbedder()
    store = MagicMock(spec=VectorStore)
    store.query.return_value = chunks
    return Retriever(embedder, store, top_k=8, min_score=0.3)


@pytest.fixture
def retriever(settings):
    chunks = [_make_chunk(f"Gradient descent is an optimisation algorithm. [{i}]", i) for i in range(3)]
    return _make_retriever(chunks, settings)


@pytest.fixture
def empty_retriever(settings):
    return _make_retriever([], settings)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_critique_returns_feedback(retriever, settings):
    feedback = "## Coverage gaps\n- Missing: bias-variance tradeoff [1].\n## What works well\nGood structure."
    svc = CritiqueService(retriever, FakeLLM([feedback]))
    answer = svc.critique("Gradient descent minimises loss.", SearchFilters(module="ml"))
    assert answer.grounded
    assert "Coverage gaps" in answer.text
    assert len(answer.sources) > 0


def test_critique_empty_draft_returns_message(retriever, settings):
    svc = CritiqueService(retriever, FakeLLM())
    answer = svc.critique("   ")
    assert not answer.grounded
    assert "provide a draft" in answer.text


def test_critique_no_results_returns_ungrounded(empty_retriever, settings):
    svc = CritiqueService(empty_retriever, FakeLLM())
    answer = svc.critique("Some essay about unrelated topics.")
    assert not answer.grounded
    assert "don't seem to cover" in answer.text


def test_critique_marks_cited_sources(retriever, settings):
    feedback = "Missing backprop [1][2]. Good intro [3]."
    svc = CritiqueService(retriever, FakeLLM([feedback]))
    answer = svc.critique("Draft about neural networks.", SearchFilters(module="ml"))
    cited = [s for s in answer.sources if s.cited]
    assert len(cited) >= 2


def test_critique_uses_module_filter(settings):
    from unittest.mock import MagicMock, patch
    from study_bot.store.vector_store import VectorStore

    embedder = StubEmbedder()
    store = MagicMock(spec=VectorStore)
    store.query.return_value = [_make_chunk("content")]
    retriever = Retriever(embedder, store, top_k=8, min_score=0.3)

    svc = CritiqueService(retriever, FakeLLM(["## Coverage gaps\nNone."]))
    svc.critique("My draft.", SearchFilters(module="deep-learning"))

    call_kwargs = store.query.call_args
    # The where clause passed to the store should include the module filter
    where = call_kwargs[0][2] if len(call_kwargs[0]) >= 3 else call_kwargs[1].get("where")
    assert where is not None
    assert "deep-learning" in str(where)


def test_critique_restores_top_k(retriever, settings):
    original_k = retriever.top_k
    svc = CritiqueService(retriever, FakeLLM(["## Coverage gaps\nNone."]))
    svc.critique("My draft.")
    assert retriever.top_k == original_k
