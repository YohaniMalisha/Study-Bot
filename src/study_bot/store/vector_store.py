"""ChromaDB vector store: add chunks, query with metadata filters, delete by document."""

import logging
from pathlib import Path
from typing import Any

import chromadb

from study_bot.models import Chunk, RetrievedChunk

logger = logging.getLogger(__name__)

COLLECTION_NAME = "chunks"
_ADD_BATCH = 1000


def build_where(
    module: str | None = None, week: int | None = None, doc_type: str | None = None
) -> dict[str, Any] | None:
    """Translate optional filters into a Chroma `where` clause."""
    conditions = [
        {key: value}
        for key, value in (("module", module), ("week", week), ("doc_type", doc_type))
        if value is not None
    ]
    if not conditions:
        return None
    return conditions[0] if len(conditions) == 1 else {"$and": conditions}


class VectorStore:
    """Persistent Chroma collection using cosine distance. Embeddings are supplied by caller."""

    def __init__(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=str(path))
        self._collection = self._client.get_or_create_collection(
            COLLECTION_NAME,
            embedding_function=None,
            configuration={"hnsw": {"space": "cosine"}},
        )

    def add(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        """Store chunks with their embeddings. Null metadata fields are omitted (Chroma rule)."""
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must have the same length")
        for start in range(0, len(chunks), _ADD_BATCH):
            batch = chunks[start : start + _ADD_BATCH]
            self._collection.add(
                ids=[c.chunk_id for c in batch],
                embeddings=embeddings[start : start + _ADD_BATCH],
                documents=[c.text for c in batch],
                metadatas=[
                    {k: v for k, v in c.to_metadata().items() if v is not None} for c in batch
                ],
            )

    def delete_document(self, doc_id: str) -> None:
        """Remove every chunk belonging to `doc_id`."""
        self._collection.delete(where={"doc_id": doc_id})

    def count(self, doc_id: str | None = None) -> int:
        """Number of chunks, optionally for one document."""
        if doc_id is None:
            return self._collection.count()
        return len(self._collection.get(where={"doc_id": doc_id}, include=[])["ids"])

    def fetch(self, where: dict[str, Any] | None = None, limit: int = 50) -> list[Chunk]:
        """Return up to `limit` chunks matching a filter, in document/chunk order.

        Uses Chroma's get() (no similarity search), so every matching chunk is eligible.
        """
        result = self._collection.get(
            where=where,
            limit=limit,
            include=["documents", "metadatas"],
        )
        chunks = [
            Chunk.from_metadata(i, d, dict(m))
            for i, d, m in zip(result["ids"], result["documents"], result["metadatas"], strict=True)
        ]
        return sorted(chunks, key=lambda c: (c.doc.source_file, c.chunk_index))

    def query(
        self, embedding: list[float], k: int, where: dict[str, Any] | None = None
    ) -> list[RetrievedChunk]:
        """Return up to `k` nearest chunks with score = cosine similarity (1 - distance)."""
        result = self._collection.query(
            query_embeddings=[embedding],
            n_results=k,
            where=where,
            include=["documents", "metadatas", "distances"],
        )
        ids = result["ids"][0]
        docs = result["documents"][0]
        metas = result["metadatas"][0]
        dists = result["distances"][0]
        return [
            RetrievedChunk(chunk=Chunk.from_metadata(i, d, dict(m)), score=1.0 - dist)
            for i, d, m, dist in zip(ids, docs, metas, dists, strict=True)
        ]
