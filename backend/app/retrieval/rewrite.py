"""Turn a follow-up question into a standalone one, using the recent conversation."""

from collections.abc import Sequence

from app.llm.base import ChatMessage, LLMClient, Usage, complete
from app.llm.prompts import rewrite_messages

HISTORY_TURNS = 4
MAX_TURN_CHARS = 600


def recent_history(history: Sequence[ChatMessage]) -> list[ChatMessage]:
    return [
        ChatMessage(turn.role, turn.content[:MAX_TURN_CHARS]) for turn in history[-HISTORY_TURNS:]
    ]


async def standalone_question(
    question: str, history: Sequence[ChatMessage], llm: LLMClient, usage: Usage
) -> str:
    """The question itself when there is no history, otherwise the LLM's rewrite."""
    recent = recent_history(history)
    if not recent:
        return question
    rewritten = await complete(llm, rewrite_messages(recent, question), usage)
    return rewritten.strip().strip('"').strip() or question
