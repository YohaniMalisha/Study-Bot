"""Local sentence-transformers embeddings (no API calls).

bge-small-en-v1.5 is a 33M-parameter model that runs fine on CPU and ranks well on retrieval
benchmarks for its size. Vectors are L2-normalised, so cosine similarity is just a dot product.
bge models are trained with an instruction prefix for *queries* (not passages), which improves
retrieval for short questions.
"""

import logging
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class Embedder(Protocol):
    """Turns text into vectors and counts tokens with the same tokenizer."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed passages for storage."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Embed a search query."""
        ...

    def count_tokens(self, text: str) -> int:
        """Number of model tokens in `text` (used to size chunks)."""
        ...


class SentenceTransformerEmbedder:
    """Embedder backed by a local sentence-transformers model, loaded lazily."""

    def __init__(self, model_name: str, batch_size: int = 32) -> None:
        self.model_name = model_name
        self.batch_size = batch_size
        self._model: SentenceTransformer | None = None

    @property
    def model(self) -> "SentenceTransformer":
        """The loaded model (downloaded on first use, then cached by Hugging Face)."""
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            logger.info("Loading embedding model %s", self.model_name)
            self._model = SentenceTransformer(self.model_name, device="cpu")
        return self._model

    def _query_prefix(self) -> str:
        return BGE_QUERY_PREFIX if "bge" in self.model_name.lower() else ""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed passages for storage."""
        if not texts:
            return []
        vectors = self.model.encode(
            texts, batch_size=self.batch_size, normalize_embeddings=True, show_progress_bar=False
        )
        return vectors.tolist()

    def embed_query(self, text: str) -> list[float]:
        """Embed a search query (with the bge instruction prefix)."""
        vector = self.model.encode(self._query_prefix() + text, normalize_embeddings=True)
        return vector.tolist()

    def count_tokens(self, text: str) -> int:
        """Number of tokens without special tokens."""
        return len(self.model.tokenizer(text, add_special_tokens=False)["input_ids"])
