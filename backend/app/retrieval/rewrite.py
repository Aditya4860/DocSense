"""Questions rewritten before search.

`standalone_question` turns a follow-up into a standalone question, using the recent
conversation. `restated_question` puts a question into the documents' technical terms, which
helps search find the passage for a question in everyday wording (README).
"""

import asyncio
import logging
import re
from collections.abc import Sequence

from app.llm.base import ChatMessage, LLMClient, LLMError, Usage, complete
from app.llm.prompts import restate_messages, rewrite_messages

logger = logging.getLogger(__name__)

HISTORY_TURNS = 4
MAX_TURN_CHARS = 600
# Restating is optional help: past this the search goes ahead with the question alone.
RESTATE_TIMEOUT_S = 5.0
# Models write IDs such as MG-2.4-002 with Unicode hyphens; the documents use ASCII ones.
UNICODE_HYPHENS_RE = re.compile("[\u2010-\u2015\u2212]")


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


def clean_restatement(reply: str) -> str | None:
    """The reply on one line with ASCII hyphens; None if the model wrote nothing."""
    return UNICODE_HYPHENS_RE.sub("-", " ".join(reply.split())) or None


async def restated_question(question: str, llm: LLMClient, usage: Usage) -> str | None:
    """The question in the documents' terms, on one line; None if the LLM fails or is slow."""
    try:
        reply = await asyncio.wait_for(
            complete(llm, restate_messages(question), usage), RESTATE_TIMEOUT_S
        )
    except (LLMError, TimeoutError) as exc:
        logger.warning("Searching without a restatement: %s", str(exc) or "timed out")
        return None
    return clean_restatement(reply)
