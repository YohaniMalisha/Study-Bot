"""Builds the configured LLM provider."""

from study_bot.config import Settings
from study_bot.llm.base import LLMError, LLMProvider, UsageLogger


def get_provider(settings: Settings, usage_logger: UsageLogger | None = None) -> LLMProvider:
    """Return the provider named by `LLM_PROVIDER` (only "gemini" for now)."""
    if settings.llm_provider == "gemini":
        from study_bot.llm.gemini import GeminiProvider

        return GeminiProvider(
            api_key=settings.gemini_api_key.get_secret_value(),
            model_main=settings.model_main,
            model_fast=settings.model_fast,
            max_retries=settings.llm_max_retries,
            usage_logger=usage_logger,
        )
    raise LLMError(f"Unknown LLM_PROVIDER '{settings.llm_provider}'")
