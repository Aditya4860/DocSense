"""SQLite tables."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any
from uuid import uuid4

from pydantic import AfterValidator
from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def new_id() -> str:
    return uuid4().hex


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """SQLite drops the timezone; every stored timestamp is UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


UtcDatetime = Annotated[datetime, AfterValidator(as_utc)]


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
    # Share of the ingestion done, 0 to 1, while processing.
    progress: float = Field(default=0.0, sa_column_kwargs={"server_default": "0"})
    is_sample: bool = False
    # Keys of its running headers and footers, left out of snippets (app/ingest/headers.py);
    # None until worked out (documents indexed before they were recorded).
    running_blocks: list[str] | None = Field(
        default=None, sa_column=Column(JSON(none_as_null=True))
    )
    # Demo mode: the hashed id of the browser that uploaded it (app/visitors.py); None is shared.
    visitor: str | None = None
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
    # Demo mode: the hashed id of the browser that started it; None is shared.
    visitor: str | None = None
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


class EvalRunStatus(StrEnum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class EvalRun(SQLModel, table=True):
    """One evaluation of a config over the test set. `metrics` holds the summary once done."""

    id: str = Field(default_factory=new_id, primary_key=True)
    config_name: str
    config: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    status: EvalRunStatus = EvalRunStatus.RUNNING
    error: str | None = None
    question_count: int = 0
    completed_count: int = 0
    metrics: dict[str, float | None] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime | None = None


class EvalResult(SQLModel, table=True):
    """How one test question fared in a run. Fields an evaluation did not measure stay None."""

    id: int | None = Field(default=None, primary_key=True)
    run_id: str = Field(foreign_key="evalrun.id", index=True)
    question_id: str
    question: str
    answerable: bool
    # The test question's wording: "document" (the documents' terms) or "everyday".
    wording: str = Field(default="document", sa_column_kwargs={"server_default": "document"})
    expected_document: str | None = None
    expected_page: int | None = None
    retrieved: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    hit: bool | None = None
    reciprocal_rank: float | None = None
    refused: bool | None = None
    answer: str | None = None
    correctness: float | None = None
    faithfulness: float | None = None
    judge_note: str | None = None
    latency_ms: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost: float | None = None
