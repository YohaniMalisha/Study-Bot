"""Gemini provider (official `google-genai` SDK) with backoff on rate limits and usage logging.

Retries use exponential backoff with full jitter: wait a random time in [0, base * 2^attempt],
so that repeated requests don't all retry in lockstep. If Gemini's 429 response says how long
to wait (RetryInfo.retryDelay), we wait at least that long.
"""

import logging
import random
import re
import time
from collections.abc import Callable
from typing import Any

from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from study_bot.llm.base import LLMError, RateLimitError, UsageLogger
from study_bot.models import LLMResponse, LLMUsage, Message

logger = logging.getLogger(__name__)

_RETRYABLE_SERVER_CODES = {500, 502, 503, 504}
_MAX_WAIT_SECONDS = 60.0


def _retry_delay_hint(error: errors.APIError) -> float | None:
    """Seconds suggested by a RetryInfo detail in the error body, if present."""
    details = error.details if isinstance(error.details, dict) else {}
    for item in details.get("error", {}).get("details", []) or []:
        if str(item.get("@type", "")).endswith("RetryInfo"):
            match = re.match(r"([\d.]+)s", str(item.get("retryDelay", "")))
            if match:
                return float(match.group(1))
    return None


def _is_rate_limit(error: errors.APIError) -> bool:
    return error.code == 429 or error.status == "RESOURCE_EXHAUSTED"


class GeminiProvider:
    """`LLMProvider` implementation backed by the Gemini API."""

    def __init__(
        self,
        api_key: str,
        model_main: str,
        model_fast: str,
        max_retries: int,
        usage_logger: UsageLogger | None = None,
        client: Any | None = None,
        sleep: Callable[[float], None] = time.sleep,
        base_delay: float = 2.0,
    ) -> None:
        if client is None and not api_key:
            raise LLMError("GEMINI_API_KEY is not set. Add it to your .env file (see README).")
        self._client = client or genai.Client(api_key=api_key)
        self.model_main = model_main
        self.model_fast = model_fast
        self.max_retries = max_retries
        self._log_usage = usage_logger or (lambda *args: None)
        self._sleep = sleep
        self._base_delay = base_delay

    def generate(
        self,
        system: str,
        messages: list[Message],
        *,
        task: str,
        json_schema: type[BaseModel] | None = None,
        fast: bool = False,
    ) -> LLMResponse:
        """Generate a reply, retrying on 429 and transient 5xx errors."""
        model = self.model_fast if fast else self.model_main
        config = types.GenerateContentConfig(system_instruction=system)
        if json_schema is not None:
            config.response_mime_type = "application/json"
            config.response_json_schema = json_schema.model_json_schema()
        contents = [
            types.Content(
                role="model" if m.role == "assistant" else "user",
                parts=[types.Part(text=m.content)],
            )
            for m in messages
        ]

        for attempt in range(self.max_retries + 1):
            try:
                response = self._client.models.generate_content(
                    model=model, contents=contents, config=config
                )
            except errors.APIError as exc:
                retryable = _is_rate_limit(exc) or exc.code in _RETRYABLE_SERVER_CODES
                status = "rate_limited" if _is_rate_limit(exc) else "error"
                self._log_usage(model, task, 0, 0, status)
                if not retryable:
                    logger.error("Gemini error %s: %s", exc.code, exc.message)
                    raise LLMError(f"Gemini request failed ({exc.code}): {exc.message}") from exc
                if attempt == self.max_retries:
                    if _is_rate_limit(exc):
                        raise RateLimitError(
                            "Gemini free-tier limit reached. Try again in a minute; if it keeps "
                            "happening, the daily quota may be used up."
                        ) from exc
                    raise LLMError("Gemini is temporarily unavailable. Try again shortly.") from exc
                self._sleep(self._backoff(attempt, exc))
                continue
            return self._to_response(response, model, task)
        raise AssertionError("unreachable")

    def _backoff(self, attempt: int, error: errors.APIError) -> float:
        wait = random.uniform(0, self._base_delay * 2**attempt)
        hint = _retry_delay_hint(error)
        if hint is not None:
            wait = max(wait, hint)
        wait = min(wait, _MAX_WAIT_SECONDS)
        logger.warning("Gemini %s; retry %d in %.1fs", error.code, attempt + 1, wait)
        return wait

    def _to_response(self, response: Any, model: str, task: str) -> LLMResponse:
        meta = getattr(response, "usage_metadata", None)
        usage = LLMUsage(
            input_tokens=getattr(meta, "prompt_token_count", None) or 0,
            output_tokens=getattr(meta, "candidates_token_count", None) or 0,
        )
        self._log_usage(model, task, usage.input_tokens, usage.output_tokens, "ok")
        text = response.text
        if not text:
            raise LLMError("Gemini returned an empty response (it may have been blocked).")
        return LLMResponse(text=text, model=model, usage=usage)
