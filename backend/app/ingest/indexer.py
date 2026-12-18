"""Ingestion orchestration: parse, chunk, embed, write Qdrant + SQLite + BM25, track status."""

import logging
import threading
import uuid
from collections.abc import Sequence
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PointStruct,
    VectorParams,
)
from sqlmodel import Session, col, delete, select

from app.config import get_settings
from app.db import get_engine
from app.ingest.chunker import TextChunk, chunk_pages, get_tokenizer
from app.ingest.embedder import get_embedder
from app.ingest.parser import PdfError, parse_pdf
from app.models import Chunk, Document, DocumentStatus
from app.retrieval.bm25 import BM25Index
from app.vector_store import get_qdrant

logger = logging.getLogger(__name__)

UPSERT_BATCH = 128
POINT_NAMESPACE = uuid.UUID("5f0d6c2e-6a43-4d0b-9a64-2f3b1e7c9d10")

# One ingestion or deletion at a time: the BM25 index is rebuilt as a whole on every change.
INDEX_LOCK = threading.Lock()


def chunk_point_id(document_id: str, chunk_index: int) -> str:
    return str(uuid.uuid5(POINT_NAMESPACE, f"{document_id}:{chunk_index}"))


def document_filter(document_id: str) -> Filter:
    return Filter(must=[FieldCondition(key="document_id", match=MatchValue(value=document_id))])


def ensure_collection(client: QdrantClient, name: str, dimension: int) -> None:
    if not client.collection_exists(name):
        client.create_collection(name, VectorParams(size=dimension, distance=Distance.COSINE))


def upsert_vectors(
    collection: str,
    chunks: Sequence[TextChunk],
    vectors: Sequence[list[float]],
    document_name: str,
) -> None:
    client = get_qdrant()
    ensure_collection(client, collection, len(vectors[0]))
    points = [
        PointStruct(
            id=chunk_point_id(chunk.document_id, chunk.chunk_index),
            vector=vector,
            payload={
                "document_id": chunk.document_id,
                "document_name": document_name,
                "page": chunk.page,
                "chunk_index": chunk.chunk_index,
                "text": chunk.text,
            },
        )
        for chunk, vector in zip(chunks, vectors, strict=True)
    ]
    for i in range(0, len(points), UPSERT_BATCH):
        client.upsert(collection, points[i : i + UPSERT_BATCH])


def delete_vectors(document_id: str) -> None:
    client, collection = get_qdrant(), get_settings().qdrant_collection
    if client.collection_exists(collection):
        client.delete(collection, points_selector=document_filter(document_id))


def rebuild_bm25(session: Session) -> None:
    rows = session.exec(
        select(Chunk.id, Chunk.document_id, Chunk.text).order_by(col(Chunk.id))
    ).all()
    triples = [(chunk_id, document_id, text) for chunk_id, document_id, text in rows]
    BM25Index.build(triples).save(get_settings().bm25_path)


def index_chunks(session: Session, document: Document, chunks: list[TextChunk]) -> None:
    vectors = get_embedder().embed_documents([chunk.text for chunk in chunks])
    # Replace whatever an earlier, interrupted or differently chunked ingestion left behind.
    delete_vectors(document.id)
    session.exec(delete(Chunk).where(col(Chunk.document_id) == document.id))
    upsert_vectors(get_settings().qdrant_collection, chunks, vectors, document.name)
    session.add_all(
        Chunk(
            id=chunk_point_id(chunk.document_id, chunk.chunk_index),
            document_id=chunk.document_id,
            page=chunk.page,
            chunk_index=chunk.chunk_index,
            text=chunk.text,
            token_count=chunk.token_count,
        )
        for chunk in chunks
    )
    session.flush()
    rebuild_bm25(session)


def _user_error(exc: Exception) -> str:
    if isinstance(exc, PdfError):
        return str(exc)
    return f"Ingestion failed: {exc}"[:300]


def _process(session: Session, document: Document) -> None:
    settings = get_settings()
    pages = parse_pdf(Path(document.file_path))
    chunks = chunk_pages(
        document.id, pages, get_tokenizer(), settings.chunk_size, settings.chunk_overlap
    )
    if not chunks:
        raise PdfError("No text could be extracted from this PDF.")
    index_chunks(session, document, chunks)
    document.page_count, document.chunk_count = len(pages), len(chunks)
    document.status, document.error = DocumentStatus.READY, None


def ingest_document(document_id: str) -> None:
    """Background task: index one document and record the outcome on its row."""
    with Session(get_engine()) as session:
        document = session.get(Document, document_id)
        if document is None:
            logger.warning("Document %s vanished before ingestion", document_id)
            return
        document.status = DocumentStatus.PROCESSING
        session.commit()
        with INDEX_LOCK:
            try:
                _process(session, document)
            except Exception as exc:
                logger.exception("Ingestion failed for %s", document_id)
                session.rollback()
                delete_vectors(document_id)
                document.status, document.error = DocumentStatus.FAILED, _user_error(exc)
            session.add(document)
            session.commit()
        logger.info("Ingested %s: %s", document.name, document.status)


def remove_document(session: Session, document: Document) -> None:
    """Delete a document's vectors, chunks, keyword entries, row and (uploaded) file."""
    with INDEX_LOCK:
        delete_vectors(document.id)
        session.exec(delete(Chunk).where(col(Chunk.document_id) == document.id))
        session.delete(document)
        session.flush()
        rebuild_bm25(session)
        session.commit()
    if not document.is_sample:
        Path(document.file_path).unlink(missing_ok=True)
