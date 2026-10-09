from pathlib import Path

import pytest

from study_bot.models import Chunk, DocType, DocumentMeta, Location
from study_bot.store.vector_store import VectorStore, build_where
from tests.conftest import StubEmbedder


def _chunks(doc_id: str, module: str, week: int | None, texts: list[str]) -> list[Chunk]:
    doc = DocumentMeta(
        doc_id=doc_id,
        source_file=f"{module}/{doc_id}.pdf",
        module=module,
        week=week,
        doc_type=DocType.SLIDES,
        file_hash="h",
    )
    return [
        Chunk(
            chunk_id=f"{doc_id}-{i}", text=t, chunk_index=i, location=Location(page=i + 1), doc=doc
        )
        for i, t in enumerate(texts)
    ]


@pytest.fixture
def store(tmp_path: Path, embedder: StubEmbedder) -> VectorStore:
    vs = VectorStore(tmp_path / "chroma")
    for chunks in (
        _chunks("a", "dl", 3, ["backpropagation uses the chain rule", "gradient descent step"]),
        _chunks("b", "nlp", None, ["attention weighs tokens", "transformers use attention"]),
    ):
        vs.add(chunks, embedder.embed_documents([c.text for c in chunks]))
    return vs


def test_build_where() -> None:
    assert build_where() is None
    assert build_where(module="dl") == {"module": "dl"}
    assert build_where(module="dl", week=3) == {"$and": [{"module": "dl"}, {"week": 3}]}


def test_query_returns_best_match_with_metadata(store: VectorStore, embedder: StubEmbedder) -> None:
    results = store.query(embedder.embed_query("chain rule backpropagation"), k=2)
    top = results[0]
    assert top.chunk.chunk_id == "a-0"
    assert top.chunk.location.page == 1
    assert top.chunk.doc.week == 3
    assert 0.5 < top.score <= 1.0001
    assert results[0].score >= results[1].score


def test_query_filters_by_module(store: VectorStore, embedder: StubEmbedder) -> None:
    results = store.query(embedder.embed_query("chain rule"), k=5, where=build_where(module="nlp"))
    assert {r.chunk.doc.module for r in results} == {"nlp"}
    assert results[0].chunk.doc.week is None  # nulls round-trip


def test_delete_document(store: VectorStore) -> None:
    assert store.count() == 4
    store.delete_document("a")
    assert store.count() == 2
    assert store.count("a") == 0


def test_query_empty_store(tmp_path: Path, embedder: StubEmbedder) -> None:
    assert VectorStore(tmp_path / "empty").query(embedder.embed_query("x"), k=3) == []


@pytest.mark.slow
def test_real_embedder_ranks_relevant_text_first() -> None:
    from study_bot.store.embeddings import SentenceTransformerEmbedder

    emb = SentenceTransformerEmbedder("BAAI/bge-small-en-v1.5")
    docs = emb.embed_documents(["Backpropagation applies the chain rule.", "Paris is in France."])
    q = emb.embed_query("How are gradients computed in neural networks?")
    sims = [sum(a * b for a, b in zip(q, d, strict=True)) for d in docs]
    assert sims[0] > sims[1]
    assert emb.count_tokens("hello world") == 2
