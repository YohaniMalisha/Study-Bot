"""Groq provider (OpenAI-compatible REST API) with backoff on rate limits.

Groq is free with no credit card required — sign up at console.groq.com.
It is used as a fallback when Gemini is unavailable (503/rate-limited).
"""

import logging
import random
import time
from collections.abc import Callable
from typing import Any

import httpx
from pydantic import BaseModel

from study_bot.llm.base import LLMError, RateLimitError, UsageLogger
from study_bot.models import LLMResponse, LLMUsage, Message

logger = logging.getLogger(__name__)

_BASE_URL = "https://api.groq.com/openai/v1/chat/completions"
_RETRYABLE_CODES = {500, 502, 503, 504}
_MAX_WAIT_SECONDS = 60.0


class GroqProvider:
    """`LLMProvider` backed by the Groq API (OpenAI-compatible endpoint)."""

    def __init__(
        self,
        api_key: str,
        model_main: str,
        model_fast: str,
        max_retries: int,
        usage_logger: UsageLogger | None = None,
        sleep: Callable[[float], None] = time.sleep,
        base_delay: float = 2.0,
    ) -> None:
        if not api_key:
            raise LLMError("GROQ_API_KEY is not set. Add it to your .env file.")
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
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
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "system", "content": system}]
            + [{"role": m.role, "content": m.content} for m in messages],
        }
        if json_schema is not None:
            # json_object mode enforces valid JSON syntax; the prompt files carry
            # the concrete example the model should follow.
            body["response_format"] = {"type": "json_object"}

        for attempt in range(self.max_retries + 1):
            try:
                resp = httpx.post(_BASE_URL, json=body, headers=self._headers, timeout=60.0)
            except httpx.TransportError as exc:
                if attempt == self.max_retries:
                    raise LLMError(f"Groq connection error: {exc}") from exc
                self._sleep(self._backoff(attempt))
                continue

            if resp.status_code == 200:
                return self._parse(resp, model, task)

            is_rate = resp.status_code == 429
            retryable = is_rate or resp.status_code in _RETRYABLE_CODES
            self._log_usage(model, task, 0, 0, "rate_limited" if is_rate else "error")

            if not retryable:
                raise LLMError(
                    f"Groq request failed ({resp.status_code}): {resp.text[:200]}"
                )
            if attempt == self.max_retries:
                if is_rate:
                    raise RateLimitError(
                        "Groq rate limit reached. Try again in a minute."
                    )
                raise LLMError("Groq is temporarily unavailable. Try again shortly.")

            wait = self._backoff(attempt)
            logger.warning("Groq %s; retry %d in %.1fs", resp.status_code, attempt + 1, wait)
            self._sleep(wait)

        raise AssertionError("unreachable")

    def _backoff(self, attempt: int) -> float:
        return min(random.uniform(0, self._base_delay * 2**attempt), _MAX_WAIT_SECONDS)

    def _parse(self, resp: httpx.Response, model: str, task: str) -> LLMResponse:
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        if not text:
            raise LLMError("Groq returned an empty response.")
        raw_usage = data.get("usage", {})
        usage = LLMUsage(
            input_tokens=raw_usage.get("prompt_tokens", 0),
            output_tokens=raw_usage.get("completion_tokens", 0),
        )
        self._log_usage(model, task, usage.input_tokens, usage.output_tokens, "ok")
        return LLMResponse(text=text, model=model, usage=usage)
