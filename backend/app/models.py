"""SQLite tables."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def new_id() -> str:
    return uuid4().hex


def utcnow() -> datetime:
    return datetime.now(UTC)


class DocumentStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class Document(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    name: str
    file_path: str
    size_bytes: int
    status: DocumentStatus = DocumentStatus.QUEUED
    error: str | None = None
    page_count: int = 0
    chunk_count: int = 0
    is_sample: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class Chunk(SQLModel, table=True):
    """One retrievable passage. The same id is used for the Qdrant point."""

    id: str = Field(primary_key=True)
    document_id: str = Field(foreign_key="document.id", index=True)
    page: int
    chunk_index: int
    text: str
    token_count: int


class Conversation(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    title: str
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Message(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    conversation_id: str = Field(foreign_key="conversation.id", index=True)
    role: str
    content: str
    sources: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    not_covered: bool = False
    latency_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost: float | None = None
    feedback: int | None = None
    created_at: datetime = Field(default_factory=utcnow)
