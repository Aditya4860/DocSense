import shutil
from pathlib import Path

import pytest
from sqlmodel import Session, col, select

from app.config import get_settings
from app.db import get_engine, init_db
from app.ingest.chunker import TextChunk
from app.ingest.indexer import (
    chunk_point_id,
    document_filter,
    ingest_document,
    remove_document,
    upsert_vectors,
)
from app.models import Chunk, Document, DocumentStatus
from app.retrieval.bm25 import BM25Index
from app.vector_store import get_qdrant
from tests.helpers import HashEmbedder

pytestmark = pytest.mark.usefixtures("fake_models")


def add_document(path: Path, name: str = "fixture.pdf") -> str:
    init_db()
    with Session(get_engine()) as session:
        document = Document(name=name, file_path=str(path), size_bytes=path.stat().st_size)
        session.add(document)
        session.commit()
        return document.id


def vector_count(document_id: str) -> int:
    collection = get_settings().qdrant_collection
    if not get_qdrant().collection_exists(collection):
        return 0
    return get_qdrant().count(collection, count_filter=document_filter(document_id)).count


def test_ingest_marks_document_ready_with_counts(fixture_pdf: Path) -> None:
    document_id = add_document(fixture_pdf)

    ingest_document(document_id)

    with Session(get_engine()) as session:
        document = session.get(Document, document_id)
        chunks = session.exec(select(Chunk).where(col(Chunk.document_id) == document_id)).all()
    assert document is not None
    assert document.status == DocumentStatus.READY
    assert document.page_count == 3
    assert document.chunk_count == len(chunks) > 0
    assert vector_count(document_id) == len(chunks)
    assert {chunk.page for chunk in chunks} <= {1, 2, 3}


def test_ingest_writes_bm25_index_and_payload(fixture_pdf: Path) -> None:
    document_id = add_document(fixture_pdf)

    ingest_document(document_id)

    index = BM25Index.load(get_settings().bm25_path)
    first_id = chunk_point_id(document_id, 0)
    point = get_qdrant().retrieve(get_settings().qdrant_collection, [first_id])[0]
    assert first_id in index.chunk_ids
    assert point.payload is not None
    assert point.payload["document_name"] == "fixture.pdf"
    assert point.payload["page"] == 1


def test_ingest_records_failure_reason(tmp_path: Path) -> None:
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"%PDF-1.4 truncated")
    document_id = add_document(broken, name="broken.pdf")

    ingest_document(document_id)

    with Session(get_engine()) as session:
        document = session.get(Document, document_id)
    assert document is not None
    assert document.status == DocumentStatus.FAILED
    assert document.error == "The file could not be read as a PDF."
    assert vector_count(document_id) == 0


def test_remove_document_clears_vectors_chunks_and_keywords(
    fixture_pdf: Path, tmp_path: Path
) -> None:
    keep_path, drop_path = tmp_path / "keep.pdf", tmp_path / "drop.pdf"
    shutil.copy(fixture_pdf, keep_path)
    shutil.copy(fixture_pdf, drop_path)
    keep_id, drop_id = add_document(keep_path, "keep.pdf"), add_document(drop_path, "drop.pdf")
    ingest_document(keep_id)
    ingest_document(drop_id)

    with Session(get_engine()) as session:
        document = session.get(Document, drop_id)
        assert document is not None
        remove_document(session, document)
        remaining = session.exec(select(Chunk.document_id).distinct()).all()

    index = BM25Index.load(get_settings().bm25_path)
    assert remaining == [keep_id]
    assert vector_count(drop_id) == 0
    assert vector_count(keep_id) > 0
    assert chunk_point_id(drop_id, 0) not in index.chunk_ids
    assert chunk_point_id(keep_id, 0) in index.chunk_ids
    assert keep_path.exists()
    assert not drop_path.exists()


def test_vectors_left_by_an_interrupted_attempt_are_replaced(fixture_pdf: Path) -> None:
    document_id = add_document(fixture_pdf)
    leftover = TextChunk(document_id, page=1, chunk_index=999, text="stale", token_count=1)
    collection = get_settings().qdrant_collection
    upsert_vectors(collection, [leftover], HashEmbedder().embed_documents(["stale"]), "x.pdf")

    ingest_document(document_id)

    with Session(get_engine()) as session:
        document = session.get(Document, document_id)
        assert document is not None
        assert vector_count(document_id) == document.chunk_count
