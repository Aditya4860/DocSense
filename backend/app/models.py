"""SQLite tables."""

from datetime import UTC, datetime
from enum import StrEnum
from uuid import uuid4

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
