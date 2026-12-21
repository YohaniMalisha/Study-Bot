"""Qdrant Cloud vector store — same public interface as VectorStore, cloud-backed."""

import hashlib
import logging
import uuid
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PayloadSchemaType,
    PointStruct,
    VectorParams,
)

from study_bot.models import Chunk, RetrievedChunk

logger = logging.getLogger(__name__)

_UPSERT_BATCH = 100

# Payload fields used in filters (delete/count by doc_id; module/week/doc_type in search).
_INDEXED_FIELDS: dict[str, PayloadSchemaType] = {
    "doc_id": PayloadSchemaType.KEYWORD,
    "module": PayloadSchemaType.KEYWORD,
    "doc_type": PayloadSchemaType.KEYWORD,
    "week": PayloadSchemaType.INTEGER,
}


def _to_uuid(chunk_id: str) -> str:
    """Convert an arbitrary chunk_id string to a deterministic UUID for Qdrant."""
    return str(uuid.UUID(bytes=hashlib.md5(chunk_id.encode()).digest()))  # noqa: S324


def _to_filter(where: dict[str, Any] | None) -> Filter | None:
    """Convert a ChromaDB-style where clause to a Qdrant Filter."""
    if not where:
        return None
    if "$and" in where:
        return Filter(must=[_one_condition(c) for c in where["$and"]])
    return Filter(must=[_one_condition(where)])


def _one_condition(cond: dict[str, Any]) -> FieldCondition:
    key, value = next(iter(cond.items()))
    return FieldCondition(key=key, match=MatchValue(value=value))


class QdrantVectorStore:
    """Qdrant-backed vector store: drop-in replacement for VectorStore."""

    def __init__(self, url: str, api_key: str, collection_name: str, vector_dim: int = 384) -> None:
        self._client = QdrantClient(url=url, api_key=api_key, timeout=20)
        self._col = collection_name
        self._dim = vector_dim
        self._ensure_collection()

    def _ensure_collection(self) -> None:
        if not self._client.collection_exists(self._col):
            self._client.create_collection(
                self._col,
                vectors_config=VectorParams(size=self._dim, distance=Distance.COSINE),
            )
        # Qdrant Cloud rejects filters on fields without a payload index, so index
        # every field we filter on. Re-creating an existing index is a no-op.
        for field, schema in _INDEXED_FIELDS.items():
            self._client.create_payload_index(self._col, field_name=field, field_schema=schema)

    # ── Write ─────────────────────────────────────────────────────────────────

    def add(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must have the same length")
        points = [
            PointStruct(
                id=_to_uuid(c.chunk_id),
                vector=emb,
                payload={
                    **{k: v for k, v in c.to_metadata().items() if v is not None},
                    "text": c.text,
                    "chunk_id": c.chunk_id,
                },
            )
            for c, emb in zip(chunks, embeddings, strict=True)
        ]
        for i in range(0, len(points), _UPSERT_BATCH):
            self._client.upsert(self._col, points=points[i : i + _UPSERT_BATCH])

    def delete_document(self, doc_id: str) -> None:
        self._client.delete(
            self._col,
            points_selector=Filter(
                must=[FieldCondition(key="doc_id", match=MatchValue(value=doc_id))]
            ),
        )

    # ── Read ──────────────────────────────────────────────────────────────────

    def count(self, doc_id: str | None = None) -> int:
        try:
            if doc_id is None:
                return self._client.count(self._col).count
            return self._client.count(
                self._col,
                count_filter=Filter(
                    must=[FieldCondition(key="doc_id", match=MatchValue(value=doc_id))]
                ),
            ).count
        except Exception:
            return 0

    def fetch(self, where: dict[str, Any] | None = None, limit: int = 50) -> list[Chunk]:
        try:
            results, _ = self._client.scroll(
                self._col,
                scroll_filter=_to_filter(where),
                limit=limit,
                with_payload=True,
                with_vectors=False,
            )
        except Exception:
            return []
        chunks = []
        for r in results:
            payload = dict(r.payload or {})
            chunk_id = payload.pop("chunk_id", str(r.id))
            text = payload.pop("text", "")
            try:
                chunks.append(Chunk.from_metadata(str(chunk_id), text, payload))
            except Exception:
                logger.warning("Could not reconstruct chunk %s", chunk_id)
        return sorted(chunks, key=lambda c: (c.doc.source_file, c.chunk_index))

    def query(
        self, embedding: list[float], k: int, where: dict[str, Any] | None = None
    ) -> list[RetrievedChunk]:
        try:
            results = self._client.search(
                self._col,
                query_vector=embedding,
                limit=k,
                query_filter=_to_filter(where),
                with_payload=True,
            )
        except Exception:
            return []
        retrieved = []
        for r in results:
            payload = dict(r.payload or {})
            chunk_id = payload.pop("chunk_id", str(r.id))
            text = payload.pop("text", "")
            try:
                chunk = Chunk.from_metadata(str(chunk_id), text, payload)
                retrieved.append(RetrievedChunk(chunk=chunk, score=r.score))
            except Exception:
                logger.warning("Could not reconstruct chunk %s", chunk_id)
        return retrieved
