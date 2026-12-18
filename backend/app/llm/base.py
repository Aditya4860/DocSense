"""Provider-neutral LLM interface. Every LLM call in the app goes through this package."""

import time
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal, Protocol

from app.config import Settings, get_settings

Role = Literal["system", "user", "assistant"]
Effort = Literal["low", "medium", "high", "xhigh", "max"]
LLMState = Literal["ok", "unreachable", "not_configured"]
PING_TTL_SECONDS = 60.0


class LLMError(Exception):
    """A provider call failed; the message is safe to show to users."""


@dataclass(frozen=True)
class RequestOptions:
    """Per-attempt timeout in seconds (between streamed chunks, once a stream starts) and the
    SDK's retries after a timeout or 5xx/429. Kept short so a stalled provider fails fast."""

    timeout: float = 30.0
    max_retries: int = 1


DEFAULT_OPTIONS = RequestOptions()


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    def record(self, input_tokens: int, output_tokens: int) -> None:
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens


class LLMClient(Protocol):
    @property
    def model(self) -> str: ...

    def stream(self, messages: Sequence[ChatMessage], usage: Usage) -> AsyncIterator[str]:
        """Yield answer text as it is generated, then add token counts to `usage`."""
        ...

    async def ping(self) -> bool:
        """Cheap reachability check that spends no tokens."""
        ...


def estimate_tokens(text: str) -> int:
    """Rough count for providers that do not report usage (about four characters a token)."""
    return (len(text) + 3) // 4


async def complete(client: LLMClient, messages: Sequence[ChatMessage], usage: Usage) -> str:
    return "".join([chunk async for chunk in client.stream(messages, usage)])


def cost(usage: Usage, settings: Settings) -> float:
    return (
        usage.input_tokens * settings.llm_price_input_per_mtok
        + usage.output_tokens * settings.llm_price_output_per_mtok
    ) / 1_000_000


@lru_cache
def get_llm(model: str = "") -> LLMClient:
    """The configured provider's client for `model` (default: LLM_MODEL)."""
    settings = get_settings()
    model = model or settings.llm_model
    if not model:
        raise LLMError("No LLM is configured. Set LLM_MODEL (and LLM_API_KEY) in .env.")
    api_key = settings.llm_api_key.get_secret_value()
    options = RequestOptions(settings.llm_timeout, settings.llm_max_retries)
    if settings.llm_provider == "anthropic":
        from app.llm.anthropic import AnthropicClient

        return AnthropicClient(api_key, model, settings.llm_effort, options)
    from app.llm.openai_compat import OpenAICompatClient

    return OpenAICompatClient(settings.llm_base_url, api_key, model, settings.llm_effort, options)


_pings: dict[str, tuple[float, bool]] = {}


async def llm_state() -> LLMState:
    """Reachability of the configured LLM, re-checked at most once a minute."""
    settings = get_settings()
    if not settings.llm_configured:
        return "not_configured"
    key = f"{settings.llm_provider}:{settings.llm_base_url}:{settings.llm_model}"
    checked_at, ok = _pings.get(key, (0.0, False))
    if time.monotonic() - checked_at > PING_TTL_SECONDS:
        ok = await get_llm().ping()
        _pings[key] = (time.monotonic(), ok)
    return "ok" if ok else "unreachable"
