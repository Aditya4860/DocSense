"""LLM calls for evaluation scripts: paced for provider rate limits, retried, JSON replies."""

import asyncio
import json
import re
import time
from collections.abc import Sequence
from typing import Any

from app.llm.base import ChatMessage, LLMClient, LLMError, Usage, complete

JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)


class Pacer:
    """Spaces calls at least `interval` seconds apart (free tiers limit requests per minute)."""

    def __init__(self, interval: float) -> None:
        self._interval = interval
        self._next_at = 0.0

    async def wait(self) -> None:
        """Reserve the next free slot before sleeping, so concurrent callers queue up."""
        now = time.monotonic()
        start = max(now, self._next_at)
        self._next_at = start + self._interval
        if start > now:
            await asyncio.sleep(start - now)


class PacedLLM:
    """An LLM client whose calls wait their turn and are retried after transient failures."""

    def __init__(
        self, client: LLMClient, pacer: Pacer, retries: int = 3, backoff: float = 15.0
    ) -> None:
        self._client = client
        self._pacer = pacer
        self._retries = retries
        self._backoff = backoff

    @property
    def model(self) -> str:
        return self._client.model

    async def ask(self, messages: Sequence[ChatMessage], usage: Usage) -> str:
        reply, _ = await self.ask_timed(messages, usage)
        return reply

    async def ask_timed(self, messages: Sequence[ChatMessage], usage: Usage) -> tuple[str, float]:
        """The reply and the seconds its successful call took (waits and retries excluded)."""
        attempt = 0
        while True:
            await self._pacer.wait()
            started = time.perf_counter()
            try:
                reply = await complete(self._client, messages, usage)
            except LLMError:
                attempt += 1
                if attempt > self._retries:
                    raise
                await asyncio.sleep(self._backoff * attempt)
                continue
            return reply, time.perf_counter() - started


def parse_json_reply(reply: str) -> dict[str, Any]:
    """The JSON object in a model reply, ignoring Markdown fences or text around it."""
    match = JSON_OBJECT_RE.search(reply)
    if match is None:
        raise ValueError("The reply contains no JSON object.")
    data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise ValueError("The reply's JSON is not an object.")
    return data
