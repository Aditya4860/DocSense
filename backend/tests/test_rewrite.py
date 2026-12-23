import asyncio
from collections.abc import AsyncIterator, Sequence

import pytest

from app.llm.base import ChatMessage, LLMError, Usage
from app.llm.prompts import RESTATE_SYSTEM_PROMPT
from app.retrieval import rewrite
from app.retrieval.rewrite import MAX_TURN_CHARS, restated_question, standalone_question
from tests.helpers import FakeLLM

HISTORY = [
    ChatMessage("user", "What is the NIST CSF?"),
    ChatMessage("assistant", "A cybersecurity framework."),
    ChatMessage("user", "Who wrote SP 800-63B?"),
    ChatMessage("assistant", "NIST."),
    ChatMessage("user", "Tell me about AAL2"),
    ChatMessage("assistant", "A" * 5000),
]


async def test_question_without_history_is_used_as_is() -> None:
    llm = FakeLLM("should not be called")

    assert await standalone_question("What is AAL2?", [], llm, Usage()) == "What is AAL2?"
    assert llm.calls == []


async def test_follow_up_is_rewritten_from_the_last_four_turns() -> None:
    llm = FakeLLM('"What authenticators does AAL2 allow?"')

    rewritten = await standalone_question("Which authenticators?", HISTORY, llm, Usage())

    assert rewritten == "What authenticators does AAL2 allow?"
    prompt = llm.calls[0][1].content
    assert "Who wrote SP 800-63B?" in prompt
    assert "Tell me about AAL2" in prompt
    assert "NIST CSF" not in prompt
    assert "A" * MAX_TURN_CHARS in prompt
    assert "A" * (MAX_TURN_CHARS + 1) not in prompt
    assert prompt.endswith("Latest question: Which authenticators?")


async def test_empty_rewrite_falls_back_to_the_question() -> None:
    llm = FakeLLM('""')

    assert await standalone_question("Which ones?", HISTORY, llm, Usage()) == "Which ones?"


class FailingLLM(FakeLLM):
    def stream(self, messages: Sequence[ChatMessage], usage: Usage) -> AsyncIterator[str]:
        raise LLMError("rate limited")


class SlowLLM(FakeLLM):
    async def stream(self, messages: Sequence[ChatMessage], usage: Usage) -> AsyncIterator[str]:
        await asyncio.sleep(5)
        yield "too late"


async def test_restatement_asks_for_the_documents_terms_on_one_line() -> None:
    llm = FakeLLM("What does MG\u20112.4\u2011002 require\nof  the\u2013provider?")

    restated = await restated_question("What's MG-2.4-002 about?", llm, Usage())

    assert restated == "What does MG-2.4-002 require of the-provider?"
    assert llm.calls == [
        [
            ChatMessage("system", RESTATE_SYSTEM_PROMPT),
            ChatMessage("user", "What's MG-2.4-002 about?"),
        ]
    ]


async def test_search_goes_ahead_without_a_restatement_when_the_llm_fails() -> None:
    assert await restated_question("Any question?", FailingLLM(), Usage()) is None
    assert await restated_question("Any question?", FakeLLM(" "), Usage()) is None


async def test_a_slow_restatement_is_abandoned(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rewrite, "RESTATE_TIMEOUT_S", 0.05)

    assert await restated_question("Any question?", SlowLLM(), Usage()) is None
