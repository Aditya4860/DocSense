from app.llm.base import ChatMessage, Usage
from app.retrieval.rewrite import MAX_TURN_CHARS, standalone_question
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
