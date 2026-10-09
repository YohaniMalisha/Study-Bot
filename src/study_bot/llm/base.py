"""Provider-agnostic LLM interface. Services depend only on this module."""

import json
import logging
from collections.abc import Callable
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from study_bot.models import LLMResponse, Message

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# (model, task, input_tokens, output_tokens, status) -> None
UsageLogger = Callable[[str, str, int, int, str], None]


class LLMError(Exception):
    """The LLM request failed; the message is safe to show to the user."""


class RateLimitError(LLMError):
    """The provider's rate limit was still hit after all retries."""


class LLMProvider(Protocol):
    """Anything that can turn a system prompt and messages into text."""

    def generate(
        self,
        system: str,
        messages: list[Message],
        *,
        task: str,
        json_schema: type[BaseModel] | None = None,
        fast: bool = False,
    ) -> LLMResponse:
        """Generate a reply.

        Args:
            system: System instructions (grounding and integrity rules + task prompt).
            messages: Conversation turns, oldest first.
            task: Short label for usage logging, e.g. "qa" or "quiz_generate".
            json_schema: If given, ask for JSON matching this Pydantic model.
            fast: Use the cheaper/faster model for bulk tasks.
        """
        ...


def generate_json(
    provider: LLMProvider,
    system: str,
    messages: list[Message],
    schema: type[T],
    *,
    task: str,
    fast: bool = False,
) -> T:
    """Generate structured output validated against `schema`; retry once on invalid JSON."""
    for attempt in (1, 2):
        response = provider.generate(system, messages, task=task, json_schema=schema, fast=fast)
        try:
            return schema.model_validate(json.loads(response.text))
        except (json.JSONDecodeError, ValidationError) as exc:
            logger.warning("Invalid JSON for %s (attempt %d): %s", task, attempt, exc)
    raise LLMError("The model returned invalid structured output twice. Please try again.")
