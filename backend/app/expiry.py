"""Demo mode: delete what visitors leave behind (app/visitors.py).

A visitor's upload is deleted VISITOR_TTL_MINUTES after it was uploaded, and a visitor's
conversation once it has gone that long without a new message. Shared documents and
conversations are never touched. Checked every few minutes while the API runs.
"""

import asyncio
import logging
from datetime import datetime, timedelta

from sqlmodel import Session, col, select

from app.api.chat import remove_conversation
from app.config import get_settings
from app.db import get_engine
from app.ingest.indexer import remove_document
from app.models import Conversation, Document, DocumentStatus, utcnow

logger = logging.getLogger(__name__)

CHECK_INTERVAL_S = 300.0
BUSY = (DocumentStatus.QUEUED, DocumentStatus.PROCESSING)


def expired_documents(session: Session, cutoff: datetime) -> list[Document]:
    """Visitors' uploads older than the cutoff; ones still being ingested wait a round."""
    return list(
        session.exec(
            select(Document).where(
                col(Document.visitor).is_not(None),
                col(Document.created_at) < cutoff,
                col(Document.status).not_in(BUSY),
            )
        )
    )


def expired_conversations(session: Session, cutoff: datetime) -> list[Conversation]:
    return list(
        session.exec(
            select(Conversation).where(
                col(Conversation.visitor).is_not(None), col(Conversation.updated_at) < cutoff
            )
        )
    )


def expire_visitor_data(now: datetime | None = None) -> tuple[int, int]:
    """Delete expired uploads and conversations; returns how many of each."""
    cutoff = (now or utcnow()) - timedelta(minutes=get_settings().visitor_ttl_minutes)
    with Session(get_engine()) as session:
        documents = expired_documents(session, cutoff)
        for document in documents:
            remove_document(session, document)
        conversations = expired_conversations(session, cutoff)
        for conversation in conversations:
            remove_conversation(session, conversation)
        session.commit()
    if documents or conversations:
        logger.info(
            "Expired %d visitor uploads and %d conversations", len(documents), len(conversations)
        )
    return len(documents), len(conversations)


async def expire_periodically(interval: float = CHECK_INTERVAL_S) -> None:
    while True:
        try:
            await asyncio.to_thread(expire_visitor_data)
        except Exception:
            logger.exception("Deleting expired visitor data failed")
        await asyncio.sleep(interval)
