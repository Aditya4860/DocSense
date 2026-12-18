"""Adapter for the Anthropic Messages API (official SDK)."""

from collections.abc import AsyncIterator, Sequence
from typing import Literal

import anthropic
from anthropic.types import Message, MessageParam, OutputConfigParam
from anthropic.types.beta import BetaMessage, BetaMessageParam, BetaOutputConfigParam

from app.llm.base import DEFAULT_OPTIONS, ChatMessage, Effort, LLMError, RequestOptions, Usage

# Thinking tokens count against this cap, so leave generous room; billing follows actual use.
MAX_OUTPUT_TOKENS = 16_000
# Models that accept server-side refusal fallbacks (re-run on a fallback model if declined).
FALLBACK_MODELS = frozenset(
    {
        "claude-fable-5-2",
        "claude-fable-5-1",
        "claude-opus-5-5",
        "claude-opus-5",
        "claude-sonnet-5-5",
    }
)
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def system_text(messages: Sequence[ChatMessage]) -> str:
    return "\n\n".join(m.content for m in messages if m.role == "system")


def turns(messages: Sequence[ChatMessage]) -> list[MessageParam]:
    return [
        {"role": "assistant", "content": m.content}
        if m.role == "assistant"
        else {"role": "user", "content": m.content}
        for m in messages
        if m.role != "system"
    ]


def beta_turns(messages: Sequence[ChatMessage]) -> list[BetaMessageParam]:
    return [
        {"role": "assistant", "content": m.content}
        if m.role == "assistant"
        else {"role": "user", "content": m.content}
        for m in messages
        if m.role != "system"
    ]


class AnthropicClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        effort: Effort | Literal[""],
        options: RequestOptions = DEFAULT_OPTIONS,
    ) -> None:
        # No key means the SDK resolves ANTHROPIC_API_KEY or an `ant auth login` profile.
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key or None, timeout=options.timeout, max_retries=options.max_retries
        )
        self._model = model
        self._effort: Effort | None = effort or None

    @property
    def model(self) -> str:
        return self._model

    async def _stream_text(self, messages: Sequence[ChatMessage]) -> AsyncIterator[str | Message]:
        config: OutputConfigParam = {"effort": self._effort} if self._effort else {}
        async with self._client.messages.stream(
            model=self._model,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=system_text(messages) or anthropic.omit,
            messages=turns(messages),
            output_config=config or anthropic.omit,
        ) as stream:
            async for text in stream.text_stream:
                yield text
            yield await stream.get_final_message()

    async def _stream_text_with_fallback(
        self, messages: Sequence[ChatMessage]
    ) -> AsyncIterator[str | BetaMessage]:
        config: BetaOutputConfigParam = {"effort": self._effort} if self._effort else {}
        async with self._client.beta.messages.stream(
            model=self._model,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=system_text(messages) or anthropic.omit,
            messages=beta_turns(messages),
            output_config=config or anthropic.omit,
            betas=[FALLBACK_BETA],
            fallbacks="default",
        ) as stream:
            async for text in stream.text_stream:
                yield text
            yield await stream.get_final_message()

    async def stream(self, messages: Sequence[ChatMessage], usage: Usage) -> AsyncIterator[str]:
        events = (
            self._stream_text_with_fallback(messages)
            if self._model in FALLBACK_MODELS
            else self._stream_text(messages)
        )
        try:
            async for item in events:
                if isinstance(item, str):
                    yield item
                    continue
                usage.record(item.usage.input_tokens, item.usage.output_tokens)
                if item.stop_reason == "refusal":
                    raise LLMError("The model declined to answer this question.")
        except anthropic.APIError as exc:
            raise LLMError(f"The language model request failed: {exc.message}") from exc

    async def ping(self) -> bool:
        try:
            await self._client.with_options(timeout=5.0, max_retries=0).models.retrieve(self._model)
        except anthropic.APIError:
            return False
        return True
