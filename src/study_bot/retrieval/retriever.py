"""Top-k semantic search with metadata filters and a relevance threshold."""

from pydantic import BaseModel

from study_bot.models import RetrievedChunk
from study_bot.store.embeddings import Embedder
from study_bot.store.vector_store import VectorStore, build_where


class SearchFilters(BaseModel):
    """Optional narrowing of a search."""

    module: str | None = None
    week: int | None = None
    doc_type: str | None = None


class Retriever:
    """Embeds the query locally and searches the vector store."""

    def __init__(
        self, embedder: Embedder, store: VectorStore, top_k: int, min_score: float
    ) -> None:
        self.embedder = embedder
        self.store = store
        self.top_k = top_k
        self.min_score = min_score

    def search(
        self, query: str, filters: SearchFilters | None = None, k: int | None = None
    ) -> list[RetrievedChunk]:
        """Top-k chunks by cosine similarity, best first, without thresholding."""
        f = filters or SearchFilters()
        where = build_where(module=f.module, week=f.week, doc_type=f.doc_type)
        return self.store.query(self.embedder.embed_query(query), k or self.top_k, where)

    def retrieve(self, query: str, filters: SearchFilters | None = None) -> list[RetrievedChunk]:
        """Top-k chunks whose score clears the relevance threshold (may be empty)."""
        return self.retrieve_many([query], filters)

    def retrieve_many(
        self, queries: list[str], filters: SearchFilters | None = None
    ) -> list[RetrievedChunk]:
        """Search with several queries and merge the results.

        A chunk found by more than one query keeps its best score. Returns the overall top-k
        that clear the relevance threshold, best first.
        """
        best: dict[str, RetrievedChunk] = {}
        for query in queries:
            for r in self.search(query, filters):
                current = best.get(r.chunk.chunk_id)
                if current is None or r.score > current.score:
                    best[r.chunk.chunk_id] = r
        ranked = sorted(best.values(), key=lambda r: r.score, reverse=True)[: self.top_k]
        return [r for r in ranked if r.score >= self.min_score]
