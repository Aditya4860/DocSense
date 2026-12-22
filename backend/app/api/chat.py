"""Streaming chat (SSE), conversation history and answer feedback.

In demo mode a visitor sees and continues only their own conversations, and questions search
the shared documents plus the visitor's own (app/visitors.py).
"""

import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from app.answer.generator import answer_events
from app.db import get_engine, get_session
from app.llm.base import ChatMessage, LLMError
from app.models import Conversation, Message, UtcDatetime, utcnow
from app.rate_limit import limit_chat
from app.visitors import Visitor, own_conversations, owns, searchable_documents

router = APIRouter(tags=["chat"])
logger = logging.getLogger(__name__)

SessionDep = Annotated[Session, Depends(get_session)]
TITLE_CHARS = 80


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    question: str = Field(min_length=1, max_length=2000)
    document_ids: list[str] | None = None


class ConversationSummary(BaseModel):
    id: str
    title: str
    updated_at: UtcDatetime


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    sources: list[dict[str, Any]]
    not_covered: bool
    latency_ms: int | None
    input_tokens: int | None
    output_tokens: int | None
    cost: float | None
    feedback: int | None


class ConversationOut(ConversationSummary):
    messages: list[MessageOut]


class FeedbackRequest(BaseModel):
    message_id: str
    rating: Literal["up", "down"] | None


def sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def get_conversation_or_404(
    session: Session, conversation_id: str, visitor: str | None
) -> Conversation:
    conversation = session.get(Conversation, conversation_id)
    if conversation is None or not owns(visitor, conversation):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    return conversation


def start_turn(
    session: Session, body: ChatRequest, visitor: str | None
) -> tuple[str, list[ChatMessage]]:
    """Find or create the conversation, load its history, and store the new question."""
    conversation = None
    if body.conversation_id:
        conversation = get_conversation_or_404(session, body.conversation_id, visitor)
    if conversation is None:
        conversation = Conversation(title=body.question.strip()[:TITLE_CHARS], visitor=visitor)
        session.add(conversation)
        session.flush()
    rows = session.exec(
        select(Message)
        .where(col(Message.conversation_id) == conversation.id)
        .order_by(col(Message.created_at))
    ).all()
    history = [
        ChatMessage("assistant" if m.role == "assistant" else "user", m.content) for m in rows
    ]
    session.add(Message(conversation_id=conversation.id, role="user", content=body.question))
    conversation.updated_at = utcnow()
    session.commit()
    return conversation.id, history


def save_answer(conversation_id: str, sources: list[dict[str, Any]], done: dict[str, Any]) -> str:
    with Session(get_engine()) as session:
        message = Message(
            conversation_id=conversation_id,
            role="assistant",
            content=done["answer"],
            sources=[] if done["not_covered"] else sources,
            not_covered=done["not_covered"],
            latency_ms=done["latency_ms"],
            input_tokens=done["input_tokens"],
            output_tokens=done["output_tokens"],
            cost=done["cost"],
        )
        session.add(message)
        conversation = session.get(Conversation, conversation_id)
        if conversation is not None:
            conversation.updated_at = utcnow()
        session.commit()
        return message.id


async def event_stream(
    conversation_id: str,
    question: str,
    history: list[ChatMessage],
    document_ids: list[str] | None,
) -> AsyncIterator[str]:
    sources: list[dict[str, Any]] = []
    try:
        async for event, data in answer_events(question, history, document_ids):
            if event == "sources":
                sources = data["sources"]
            if event == "done":
                data |= {
                    "message_id": save_answer(conversation_id, sources, data),
                    "conversation_id": conversation_id,
                }
            yield sse(event, data)
    except LLMError as exc:
        yield sse("error", {"message": str(exc), "conversation_id": conversation_id})
    except Exception:
        logger.exception("Answering failed")
        message = "Something went wrong while answering. Please try again."
        yield sse("error", {"message": message, "conversation_id": conversation_id})


@router.post("/chat")
@limit_chat
def chat(
    request: Request, body: ChatRequest, session: SessionDep, visitor: Visitor
) -> StreamingResponse:
    document_ids = searchable_documents(session, visitor, body.document_ids)
    conversation_id, history = start_turn(session, body, visitor)
    return StreamingResponse(
        event_stream(conversation_id, body.question, history, document_ids),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/conversations")
def list_conversations(session: SessionDep, visitor: Visitor) -> list[ConversationSummary]:
    rows = session.exec(
        select(Conversation)
        .where(own_conversations(visitor))
        .order_by(col(Conversation.updated_at).desc())
    ).all()
    return [ConversationSummary.model_validate(row, from_attributes=True) for row in rows]


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: str, session: SessionDep, visitor: Visitor
) -> ConversationOut:
    conversation = get_conversation_or_404(session, conversation_id, visitor)
    messages = session.exec(
        select(Message)
        .where(col(Message.conversation_id) == conversation_id)
        .order_by(col(Message.created_at))
    ).all()
    return ConversationOut(
        id=conversation.id,
        title=conversation.title,
        updated_at=conversation.updated_at,
        messages=[MessageOut.model_validate(m, from_attributes=True) for m in messages],
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: str, session: SessionDep, visitor: Visitor) -> None:
    remove_conversation(session, get_conversation_or_404(session, conversation_id, visitor))
    session.commit()


def remove_conversation(session: Session, conversation: Conversation) -> None:
    """Delete a conversation and its messages (the caller commits)."""
    for message in session.exec(
        select(Message).where(col(Message.conversation_id) == conversation.id)
    ).all():
        session.delete(message)
    session.delete(conversation)


@router.post("/feedback", status_code=status.HTTP_204_NO_CONTENT)
def feedback(body: FeedbackRequest, session: SessionDep, visitor: Visitor) -> None:
    message = session.get(Message, body.message_id)
    conversation = session.get(Conversation, message.conversation_id) if message else None
    if (
        message is None
        or message.role != "assistant"
        or conversation is None
        or not owns(visitor, conversation)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
    message.feedback = {"up": 1, "down": -1, None: None}[body.rating]
    session.add(message)
    session.commit()
