"""Composition root: builds the shared objects once from settings (used by CLI and UI)."""

from functools import cached_property
from pathlib import Path

from pydantic import SecretStr

from study_bot.config import Settings, get_settings
from study_bot.explore.web import WebSearcher
from study_bot.ingestion.image_transcriber import ImageTranscriber
from study_bot.ingestion.pipeline import IngestionPipeline
from study_bot.ingestion.transcribe import Transcriber
from study_bot.llm.base import LLMProvider
from study_bot.llm.factory import get_provider
from study_bot.retrieval.retriever import Retriever
from study_bot.services.chats import ChatService
from study_bot.services.critique import CritiqueService
from study_bot.services.library import LibraryService
from study_bot.services.qa import QAService
from study_bot.services.study import StudyService
from study_bot.store.chats import ChatStore
from study_bot.store.embeddings import SentenceTransformerEmbedder
from study_bot.store.registry import Registry
from study_bot.store.vector_store import VectorStore


class Container:
    """Lazily constructed application components. Heavy objects load only when first used."""

    def __init__(
        self,
        user_id: str = "",
        groq_api_key: str = "",
        settings: Settings | None = None,
    ) -> None:
        base = settings or get_settings()
        if user_id:
            # Per-user data directory isolates all storage for this user.
            user_dir: Path = base.data_dir / "users" / user_id
            user_dir.mkdir(parents=True, exist_ok=True)
            self.settings = base.model_copy(update={
                "data_dir": user_dir,
                "groq_api_key": SecretStr(groq_api_key) if groq_api_key else base.groq_api_key,
            })
        else:
            self.settings = base

    @cached_property
    def registry(self) -> Registry:
        return Registry(self.settings.db_path)

    @cached_property
    def embedder(self) -> SentenceTransformerEmbedder:
        return SentenceTransformerEmbedder(self.settings.embedding_model)

    @cached_property
    def store(self) -> VectorStore:
        return VectorStore(self.settings.chroma_dir)

    @cached_property
    def transcriber(self) -> Transcriber:
        return Transcriber(self.settings.whisper_model, self.settings.transcripts_dir)

    @cached_property
    def image_transcriber(self) -> ImageTranscriber | None:
        if self.settings.llm_provider != "gemini":
            return None
        api_key = self.settings.gemini_api_key.get_secret_value()
        if not api_key:
            return None
        from google import genai
        client = genai.Client(api_key=api_key)
        return ImageTranscriber(
            client,
            self.settings.model_main,
            self.settings.transcripts_dir,
            self.registry.log_usage,
        )

    @cached_property
    def pipeline(self) -> IngestionPipeline:
        return IngestionPipeline(
            self.settings,
            self.embedder,
            self.store,
            self.registry,
            self.transcriber,
            self.image_transcriber,
        )

    @cached_property
    def retriever(self) -> Retriever:
        return Retriever(
            self.embedder, self.store, self.settings.top_k, self.settings.min_relevance_score
        )

    @cached_property
    def llm(self) -> LLMProvider:
        return get_provider(self.settings, usage_logger=self.registry.log_usage)

    @cached_property
    def web(self) -> WebSearcher:
        return WebSearcher.from_settings(
            self.settings.contact_email,
            self.settings.semantic_scholar_api_key.get_secret_value(),
            paper_limit=self.settings.paper_search_limit,
        )

    @cached_property
    def qa(self) -> QAService:
        return QAService(self.retriever, self.llm, self.web)

    @cached_property
    def chats(self) -> ChatService:
        return ChatService(ChatStore(self.settings.db_path))

    @cached_property
    def library(self) -> LibraryService:
        return LibraryService(self.settings, self.pipeline, self.registry)

    @cached_property
    def study(self) -> StudyService:
        return StudyService(self.store, self.llm, self.registry)

    @cached_property
    def critique(self) -> CritiqueService:
        return CritiqueService(self.retriever, self.llm)
