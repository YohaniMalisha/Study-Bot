"""Builds the configured LLM provider, with optional Groq fallback."""

from study_bot.config import Settings
from study_bot.llm.base import FallbackProvider, LLMError, LLMProvider, UsageLogger


def get_provider(settings: Settings, usage_logger: UsageLogger | None = None) -> LLMProvider:
    """Return the configured provider.

    - Both keys set → Gemini primary, Groq fallback.
    - Only GROQ_API_KEY set → Groq only (useful for testing).
    - Only GEMINI_API_KEY set → Gemini only.
    """
    gemini_key = settings.gemini_api_key.get_secret_value()
    groq_key = settings.groq_api_key.get_secret_value()

    if not gemini_key and not groq_key:
        raise LLMError(
            "No LLM API key found. Set GEMINI_API_KEY or GROQ_API_KEY in your .env file."
        )

    if groq_key and not gemini_key:
        from study_bot.llm.groq import GroqProvider
        return GroqProvider(
            api_key=groq_key,
            model_main=settings.groq_model_main,
            model_fast=settings.groq_model_fast,
            max_retries=settings.llm_max_retries,
            usage_logger=usage_logger,
        )

    primary = _build_primary(settings, usage_logger)
    if groq_key:
        from study_bot.llm.groq import GroqProvider

        fallback = GroqProvider(
            api_key=groq_key,
            model_main=settings.groq_model_main,
            model_fast=settings.groq_model_fast,
            max_retries=settings.llm_max_retries,
            usage_logger=usage_logger,
        )
        return FallbackProvider(primary, fallback)
    return primary


def _build_primary(settings: Settings, usage_logger: UsageLogger | None) -> LLMProvider:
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
