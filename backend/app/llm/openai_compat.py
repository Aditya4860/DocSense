"""Adapter for any OpenAI-compatible chat API: Groq, Gemini, OpenAI, Ollama, OpenRouter."""

from collections.abc import AsyncIterator, Sequence
from typing import Literal

import openai
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletionMessageParam

from app.llm.base import (
    DEFAULT_OPTIONS,
    ChatMessage,
    Effort,
    LLMError,
    RequestOptions,
    Usage,
    estimate_tokens,
)

# Reasoning models (Gemini 3+, OpenAI o-series) count thinking tokens against this cap.
MAX_OUTPUT_TOKENS = 8192
ERROR_CHARS = 500


def error_detail(exc: openai.APIError) -> str:
    """The provider's own message (Gemini wraps it in a list), on one line."""
    body = exc.body[0] if isinstance(exc.body, list) and exc.body else exc.body
    error = body.get("error", body) if isinstance(body, dict) else None
    message = error.get("message") if isinstance(error, dict) else None
    text = message if isinstance(message, str) else exc.message
    return " ".join(text.split())[:ERROR_CHARS]


def to_openai(message: ChatMessage) -> ChatCompletionMessageParam:
    if message.role == "system":
        return {"role": "system", "content": message.content}
    if message.role == "assistant":
        return {"role": "assistant", "content": message.content}
    return {"role": "user", "content": message.content}


class OpenAICompatClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        effort: Effort | Literal[""] = "",
        options: RequestOptions = DEFAULT_OPTIONS,
    ) -> None:
        # Local servers such as Ollama accept any key, but the SDK requires one.
        self._client = AsyncOpenAI(
            base_url=base_url,
            api_key=api_key or "unused",
            timeout=options.timeout,
            max_retries=options.max_retries,
        )
        self._model = model
        self._effort: Effort | None = effort or None

    @property
    def model(self) -> str:
        return self._model

    async def stream(self, messages: Sequence[ChatMessage], usage: Usage) -> AsyncIterator[str]:
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[to_openai(message) for message in messages],
                temperature=0,
                max_tokens=MAX_OUTPUT_TOKENS,
                reasoning_effort=self._effort or openai.omit,
                stream=True,
                stream_options={"include_usage": True},
            )
            produced: list[str] = []
            reported: tuple[int, int] | None = None
            async for chunk in response:
                if chunk.usage:
                    # Some providers (Gemini) send running totals on every chunk: keep the last.
                    reported = (chunk.usage.prompt_tokens, chunk.usage.completion_tokens)
                text = chunk.choices[0].delta.content if chunk.choices else None
                if text:
                    produced.append(text)
                    yield text
        except openai.APIError as exc:
            raise LLMError(f"The language model request failed: {error_detail(exc)}") from exc
        if reported is None:
            prompt = " ".join(message.content for message in messages)
            reported = (estimate_tokens(prompt), estimate_tokens("".join(produced)))
        usage.record(*reported)

    async def ping(self) -> bool:
        try:
            await self._client.with_options(timeout=5.0, max_retries=0).models.list()
        except openai.APIError:
            return False
        return True
