from pathlib import Path

import pytest

from study_bot.models import Chunk, DocType, DocumentMeta, Location, RetrievedChunk
from study_bot.retrieval.formatter import format_context, source_label, to_source_refs
from study_bot.retrieval.retriever import Retriever, SearchFilters
from study_bot.store.vector_store import VectorStore
from tests.conftest import StubEmbedder


def _chunk(cid: str, text: str, module: str = "dl", week: int | None = 3, page: int = 1) -> Chunk:
    doc = DocumentMeta(
        doc_id=cid,
        source_file=f"raw/{module}/{cid}.pdf",
        module=module,
        week=week,
        doc_type=DocType.SLIDES,
        file_hash="h",
    )
    return Chunk(
        chunk_id=f"{cid}-0", text=text, chunk_index=0, location=Location(page=page), doc=doc
    )


@pytest.fixture
def retriever(tmp_path: Path, embedder: StubEmbedder) -> Retriever:
    store = VectorStore(tmp_path / "chroma")
    chunks = [
        _chunk("a", "backpropagation applies the chain rule to gradients"),
        _chunk("b", "attention mechanisms weigh tokens", module="nlp", week=None),
    ]
    store.add(chunks, embedder.embed_documents([c.text for c in chunks]))
    return Retriever(embedder, store, top_k=5, min_score=0.3)


def test_retrieve_applies_threshold(retriever: Retriever) -> None:
    results = retriever.retrieve("chain rule backpropagation")
    assert [r.chunk.doc.doc_id for r in results] == ["a"]
    assert retriever.retrieve("completely unrelated cooking recipe") == []


def test_search_respects_filters(retriever: Retriever) -> None:
    results = retriever.search("chain rule", SearchFilters(module="nlp"))
    assert [r.chunk.doc.module for r in results] == ["nlp"]


def test_formatter_numbers_and_labels_sources() -> None:
    results = [
        RetrievedChunk(chunk=_chunk("a", "Text A", page=4), score=0.8),
        RetrievedChunk(chunk=_chunk("b", "Text B", module="nlp", week=None, page=2), score=0.6),
    ]
    assert source_label(results[0]) == "raw/dl/a.pdf, p. 4 (dl, week 3)"
    ctx = format_context(results)
    assert ctx.startswith("<sources>\n[1] raw/dl/a.pdf, p. 4 (dl, week 3)\nText A")
    assert "[2] raw/nlp/b.pdf, p. 2 (nlp)\nText B" in ctx
    refs = to_source_refs(results, cited={2})
    assert [(r.number, r.cited, r.location_label) for r in refs] == [
        (1, False, "p. 4"),
        (2, True, "p. 2"),
    ]


def test_retrieve_many_merges_and_keeps_best_score(retriever: Retriever) -> None:
    single = retriever.search("chain rule backpropagation")
    best_a = next(r.score for r in single if r.chunk.doc.doc_id == "a")
    merged = retriever.retrieve_many(["cooking recipe", "chain rule backpropagation"])
    assert [r.chunk.doc.doc_id for r in merged] == ["a"]
    assert merged[0].score == pytest.approx(best_a)
