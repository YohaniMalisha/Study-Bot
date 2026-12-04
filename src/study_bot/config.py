"""Typed application settings loaded from environment variables and `.env`."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration. Nothing else in the code hardcodes paths, models or keys."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # LLM — primary (Gemini)
    llm_provider: str = "gemini"
    gemini_api_key: SecretStr = SecretStr("")
    model_main: str = "gemini-3.8-flash"
    model_fast: str = "gemini-3.5-flash-lite"
    llm_max_retries: int = Field(default=5, ge=0)
    llm_daily_request_warning: int = 1000

    # LLM — fallback (Groq, free, no credit card — console.groq.com)
    groq_api_key: SecretStr = SecretStr("")
    groq_model_main: str = "openai/gpt-oss-120b"
    groq_model_fast: str = "openai/gpt-oss-20b"

    # Local models
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    whisper_model: str = "tiny"

    # Retrieval
    data_dir: Path = Path("./data")
    chunk_size_tokens: int = Field(default=400, gt=0)
    chunk_overlap_tokens: int = Field(default=60, ge=0)
    top_k: int = Field(default=8, gt=0)
    min_relevance_score: float = 0.6

    # Exploration (Phase 4)
    paper_search_limit: int = 10
    semantic_scholar_api_key: SecretStr = SecretStr("")
    contact_email: str = ""
    web_search_enabled: bool = False

    # Cloud storage (optional — set for Streamlit Community Cloud deployment)
    # Supabase: use the "Session pooler" connection string from Project Settings → Database
    database_url: str = ""
    # Qdrant Cloud: cluster URL and API key from cloud.qdrant.io
    qdrant_url: str = ""
    qdrant_api_key: SecretStr = SecretStr("")
    # Embedding dimension — must match EMBEDDING_MODEL (bge-small-en-v1.5 = 384)
    embedding_dim: int = 384

    # Phone access (Phase 2)
    app_password: SecretStr = SecretStr("")

    @property
    def raw_dir(self) -> Path:
        """Folder holding original files, organised as `<module>/week_<nn>/`."""
        return self.data_dir / "raw"

    @property
    def chroma_dir(self) -> Path:
        """ChromaDB persistent store."""
        return self.data_dir / "chroma"

    @property
    def db_path(self) -> Path:
        """SQLite registry file."""
        return self.data_dir / "study_bot.db"

    @property
    def transcripts_dir(self) -> Path:
        """Cached transcripts of recordings (JSON), keyed by file hash."""
        return self.data_dir / "transcripts"


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance."""
    return Settings()
