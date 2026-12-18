"""Ingestion to pick up when the API starts, run in a background thread.

Documents left queued or processing by a stopped server are ingested again (their files are
on disk). With LOAD_SAMPLES_ON_STARTUP, sample PDFs not loaded yet are added and failed ones
retried, so a container with fresh storage serves the samples without a manual step.
"""

import logging
import threading
from collections.abc import Sequence

from sqlmodel import Session, col, select

from app.db import get_engine
from app.ingest.indexer import ingest_document
from app.ingest.load_samples import register_new_samples
from app.models import Document, DocumentStatus

logger = logging.getLogger(__name__)

UNFINISHED = (DocumentStatus.QUEUED, DocumentStatus.PROCESSING)


def interrupted_documents(session: Session) -> list[str]:
    return list(session.exec(select(Document.id).where(col(Document.status).in_(UNFINISHED))))


def failed_samples(session: Session) -> list[str]:
    return list(
        session.exec(
            select(Document.id).where(
                col(Document.is_sample), Document.status == DocumentStatus.FAILED
            )
        )
    )


def ingest_all(document_ids: Sequence[str]) -> None:
    for document_id in document_ids:
        ingest_document(document_id)
    logger.info("Startup ingestion finished: %d documents", len(document_ids))


def resume_ingestion(include_samples: bool) -> threading.Thread | None:
    """Queue the work now (so the Documents page shows it) and ingest in the background."""
    with Session(get_engine()) as session:
        pending = interrupted_documents(session)
        if include_samples:
            pending += failed_samples(session) + register_new_samples(session)
    if not pending:
        return None
    logger.info("Ingesting %d documents in the background", len(pending))
    thread = threading.Thread(
        target=ingest_all, args=(pending,), name="startup-ingest", daemon=True
    )
    thread.start()
    return thread
