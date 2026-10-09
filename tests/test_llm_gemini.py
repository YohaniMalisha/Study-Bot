from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from google.genai import errors
from pydantic import BaseModel

from study_bot.llm.base import LLMError, RateLimitError, generate_json
from study_bot.llm.gemini import GeminiProvider
from study_bot.models import Message
from tests.conftest import FakeLLM


def _rate_limit_error(retry_delay: str | None = None) -> errors.ClientError:
    details = []
    if retry_delay:
        details = [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry_delay}]
    body = {
        "error": {
            "code": 429,
            "status": "RESOURCE_EXHAUSTED",
            "message": "quota exceeded",
            "details": details,
        }
    }
    return errors.ClientError(429, body)


def _ok_response(text: str = "answer [1]") -> SimpleNamespace:
    usage = SimpleNamespace(prompt_token_count=120, candidates_token_count=30)
    return SimpleNamespace(text=text, usage_metadata=usage)


def _provider(side_effect: list, max_retries: int = 3):
    client = MagicMock()
    client.models.generate_content.side_effect = side_effect
    usage: list[tuple] = []
    sleeps: list[float] = []
    provider = GeminiProvider(
        api_key="k",
        model_main="main-model",
        model_fast="fast-model",
        max_retries=max_retries,
        usage_logger=lambda *row: usage.append(row),
        client=client,
        sleep=sleeps.append,
    )
    return provider, client, usage, sleeps


MSGS = [Message(role="user", content="hi")]


def test_success_logs_usage_and_returns_text() -> None:
    provider, client, usage, sleeps = _provider([_ok_response()])
    resp = provider.generate("sys", MSGS, task="qa")
    assert resp.text == "answer [1]" and resp.model == "main-model"
    assert resp.usage.input_tokens == 120
    assert usage == [("main-model", "qa", 120, 30, "ok")]
    assert sleeps == []
    config = client.models.generate_content.call_args.kwargs["config"]
    assert config.system_instruction == "sys"


def test_fast_flag_uses_fast_model() -> None:
    provider, client, _, _ = _provider([_ok_response()])
    assert provider.generate("s", MSGS, task="bulk", fast=True).model == "fast-model"


def test_retries_429_then_succeeds() -> None:
    provider, _, usage, sleeps = _provider(
        [_rate_limit_error(), _rate_limit_error(), _ok_response()]
    )
    assert provider.generate("s", MSGS, task="qa").text == "answer [1]"
    assert [row[-1] for row in usage] == ["rate_limited", "rate_limited", "ok"]
    assert len(sleeps) == 2
    assert 0 <= sleeps[0] <= 2.0 and 0 <= sleeps[1] <= 4.0  # full jitter, base 2s


def test_retry_delay_hint_is_respected() -> None:
    provider, _, _, sleeps = _provider([_rate_limit_error("7s"), _ok_response()])
    provider.generate("s", MSGS, task="qa")
    assert sleeps == [7.0]


def test_raises_rate_limit_error_after_max_retries() -> None:
    provider, client, usage, sleeps = _provider([_rate_limit_error()] * 4, max_retries=3)
    with pytest.raises(RateLimitError, match="limit reached"):
        provider.generate("s", MSGS, task="qa")
    assert client.models.generate_content.call_count == 4
    assert len(sleeps) == 3
    assert len(usage) == 4


def test_non_retryable_error_fails_immediately() -> None:
    bad = errors.ClientError(
        400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "bad"}}
    )
    provider, client, _, sleeps = _provider([bad])
    with pytest.raises(LLMError, match="400"):
        provider.generate("s", MSGS, task="qa")
    assert client.models.generate_content.call_count == 1 and sleeps == []


def test_server_error_is_retried() -> None:
    unavailable = errors.ServerError(
        503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "x"}}
    )
    provider, _, _, _ = _provider([unavailable, _ok_response()])
    assert provider.generate("s", MSGS, task="qa").text == "answer [1]"


def test_empty_response_raises() -> None:
    provider, _, _, _ = _provider([_ok_response(text="")])
    with pytest.raises(LLMError, match="empty"):
        provider.generate("s", MSGS, task="qa")


def test_assistant_role_maps_to_model_and_json_schema_is_set() -> None:
    class Out(BaseModel):
        x: int

    provider, client, _, _ = _provider([_ok_response('{"x": 1}')])
    msgs = [Message(role="user", content="a"), Message(role="assistant", content="b")]
    provider.generate("s", msgs, task="t", json_schema=Out)
    kwargs = client.models.generate_content.call_args.kwargs
    assert [c.role for c in kwargs["contents"]] == ["user", "model"]
    assert kwargs["config"].response_mime_type == "application/json"
    assert kwargs["config"].response_json_schema["properties"]["x"]["type"] == "integer"


def test_missing_api_key_raises_clear_error() -> None:
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        GeminiProvider(api_key="", model_main="m", model_fast="f", max_retries=1)


class _Item(BaseModel):
    name: str


def test_generate_json_retries_once_on_invalid_json() -> None:
    llm = FakeLLM(["not json", '{"name": "ok"}'])
    assert generate_json(llm, "s", MSGS, _Item, task="t").name == "ok"
    assert len(llm.calls) == 2


def test_generate_json_fails_after_two_invalid() -> None:
    llm = FakeLLM(["nope", '{"wrong": 1}'])
    with pytest.raises(LLMError, match="invalid structured output"):
        generate_json(llm, "s", MSGS, _Item, task="t")
