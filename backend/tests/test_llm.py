from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx2 as httpx
import openai
import pytest

from app.config import get_settings
from app.llm.anthropic import FALLBACK_BETA, AnthropicClient
from app.llm.base import ChatMessage, LLMError, Usage, complete, cost, get_llm, llm_state
from app.llm.openai_compat import OpenAICompatClient
from tests.helpers import reset_caches

MESSAGES = [ChatMessage("system", "Be brief."), ChatMessage("user", "Hi?")]


async def aiter_of(items: Sequence[object]) -> AsyncIterator[object]:
    for item in items:
        yield item


def openai_chunk(text: str | None = None, usage: tuple[int, int] | None = None) -> SimpleNamespace:
    choices = [] if text is None else [SimpleNamespace(delta=SimpleNamespace(content=text))]
    reported = None
    if usage:
        reported = SimpleNamespace(prompt_tokens=usage[0], completion_tokens=usage[1])
    return SimpleNamespace(choices=choices, usage=reported)


def stub_openai(
    monkeypatch: pytest.MonkeyPatch, client: OpenAICompatClient, chunks: list[SimpleNamespace]
) -> dict[str, object]:
    """Replace the SDK client; returns the keyword arguments of the request it receives."""
    sent: dict[str, object] = {}

    async def create(**kwargs: object) -> AsyncIterator[object]:
        sent.update(kwargs)
        return aiter_of(chunks)

    completions = SimpleNamespace(create=create)
    monkeypatch.setattr(
        client, "_client", SimpleNamespace(chat=SimpleNamespace(completions=completions))
    )
    return sent


def stub_anthropic(
    monkeypatch: pytest.MonkeyPatch, client: AnthropicClient, stop_reason: str = "end_turn"
) -> dict[str, dict[str, object]]:
    """Replace the SDK client; returns the request arguments keyed by 'messages' or 'beta'."""
    calls: dict[str, dict[str, object]] = {}
    final = SimpleNamespace(
        usage=SimpleNamespace(input_tokens=40, output_tokens=5), stop_reason=stop_reason
    )

    async def get_final_message() -> SimpleNamespace:
        return final

    def endpoint(name: str) -> SimpleNamespace:
        @asynccontextmanager
        async def stream(**kwargs: object) -> AsyncIterator[SimpleNamespace]:
            calls[name] = kwargs
            yield SimpleNamespace(
                text_stream=aiter_of(["Answer", " [1]"]), get_final_message=get_final_message
            )

        return SimpleNamespace(stream=stream)

    stub = SimpleNamespace(
        messages=endpoint("messages"), beta=SimpleNamespace(messages=endpoint("beta"))
    )
    monkeypatch.setattr(client, "_client", stub)
    return calls


async def test_openai_compat_streams_text_and_reported_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = OpenAICompatClient("http://llm.test/v1", "key", "model-x")
    chunks = [openai_chunk("Hel"), openai_chunk("lo"), openai_chunk(usage=(12, 3))]
    sent = stub_openai(monkeypatch, client, chunks)
    usage = Usage()

    assert await complete(client, MESSAGES, usage) == "Hello"
    assert (usage.input_tokens, usage.output_tokens) == (12, 3)
    assert sent["model"] == "model-x"
    assert sent["temperature"] == 0
    assert sent["stream_options"] == {"include_usage": True}
    assert sent["messages"] == [
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": "Hi?"},
    ]
    assert sent["reasoning_effort"] is openai.omit


async def test_openai_compat_counts_running_usage_totals_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = OpenAICompatClient("http://llm.test/v1", "key", "gemini-x")
    chunks = [openai_chunk("A", (8, 1)), openai_chunk(" B", (8, 6)), openai_chunk(usage=(8, 6))]
    stub_openai(monkeypatch, client, chunks)
    usage = Usage()

    assert await complete(client, MESSAGES, usage) == "A B"
    assert (usage.input_tokens, usage.output_tokens) == (8, 6)


async def test_openai_compat_reports_the_providers_error_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = OpenAICompatClient("http://llm.test/v1", "key", "gemini-x")
    request = httpx.Request("POST", "http://llm.test/v1/chat/completions")
    body = [{"error": {"code": 429, "message": "Quota exceeded.\n* limit: 20 per day"}}]
    quota = openai.RateLimitError(
        "Error code: 429", response=httpx.Response(429, request=request), body=body
    )

    async def create(**kwargs: object) -> None:
        raise quota

    completions = SimpleNamespace(create=create)
    monkeypatch.setattr(
        client, "_client", SimpleNamespace(chat=SimpleNamespace(completions=completions))
    )

    with pytest.raises(LLMError, match=r"failed: Quota exceeded\. \* limit: 20 per day$"):
        await complete(client, MESSAGES, Usage())


async def test_openai_compat_sends_reasoning_effort_when_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = OpenAICompatClient("http://llm.test/v1", "key", "gemini-x", "low")
    sent = stub_openai(monkeypatch, client, [openai_chunk("Hi")])

    await complete(client, MESSAGES, Usage())

    assert sent["reasoning_effort"] == "low"


async def test_openai_compat_estimates_usage_when_none_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = OpenAICompatClient("http://llm.test/v1", "", "model-x")
    stub_openai(monkeypatch, client, [openai_chunk("Hello there")])
    usage = Usage()

    await complete(client, MESSAGES, usage)

    assert usage.input_tokens > 0
    assert usage.output_tokens == 3


async def test_anthropic_sends_system_separately_and_records_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = AnthropicClient("key", "claude-haiku-5-5", "low")
    calls = stub_anthropic(monkeypatch, client)
    usage = Usage()

    assert await complete(client, MESSAGES, usage) == "Answer [1]"
    sent = calls["messages"]
    assert sent["system"] == "Be brief."
    assert sent["messages"] == [{"role": "user", "content": "Hi?"}]
    assert sent["output_config"] == {"effort": "low"}
    assert "temperature" not in sent
    assert (usage.input_tokens, usage.output_tokens) == (40, 5)


async def test_anthropic_enables_refusal_fallbacks_on_supported_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = AnthropicClient("key", "claude-opus-5-5", "")
    calls = stub_anthropic(monkeypatch, client)

    await complete(client, MESSAGES, Usage())

    assert list(calls) == ["beta"]
    assert calls["beta"]["betas"] == [FALLBACK_BETA]
    assert calls["beta"]["fallbacks"] == "default"


async def test_anthropic_refusal_becomes_a_user_facing_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = AnthropicClient("key", "claude-haiku-5-5", "")
    stub_anthropic(monkeypatch, client, stop_reason="refusal")

    with pytest.raises(LLMError, match="declined"):
        await complete(client, MESSAGES, Usage())


def test_get_llm_requires_a_model() -> None:
    with pytest.raises(LLMError, match="LLM_MODEL"):
        get_llm()


def test_get_llm_picks_the_adapter_for_the_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "some-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    reset_caches()
    assert isinstance(get_llm(), OpenAICompatClient)

    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    reset_caches()
    assert isinstance(get_llm(), AnthropicClient)


async def test_llm_state_without_a_model_is_not_configured() -> None:
    assert await llm_state() == "not_configured"


def test_cost_uses_prices_per_million_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PRICE_INPUT_PER_MTOK", "2")
    monkeypatch.setenv("LLM_PRICE_OUTPUT_PER_MTOK", "10")
    reset_caches()

    assert cost(Usage(1_000_000, 100_000), get_settings()) == pytest.approx(3.0)


@pytest.mark.parametrize(
    ("provider", "client_type"),
    [("openai_compat", OpenAICompatClient), ("anthropic", AnthropicClient)],
)
def test_timeout_and_retries_come_from_settings(
    monkeypatch: pytest.MonkeyPatch, provider: str, client_type: type
) -> None:
    for name, value in {
        "LLM_PROVIDER": provider,
        "LLM_MODEL": "model-x",
        "LLM_API_KEY": "key",
        "LLM_TIMEOUT": "12",
        "LLM_MAX_RETRIES": "0",
    }.items():
        monkeypatch.setenv(name, value)
    reset_caches()

    client = get_llm()

    assert isinstance(client, client_type)
    assert isinstance(client, OpenAICompatClient | AnthropicClient)
    assert (client._client.timeout, client._client.max_retries) == (12.0, 0)
