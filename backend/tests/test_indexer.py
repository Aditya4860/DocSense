import shutil
import threading
from collections.abc import Sequence
from pathlib import Path

import pytest
from sqlmodel import Session, col, select

from app.config import get_settings
from app.db import get_engine, init_db
from app.ingest import indexer
from app.ingest.chunker import TextChunk
from app.ingest.indexer import (
    chunk_point_id,
    document_filter,
    ingest_document,
    remove_document,
    upsert_vectors,
)
from app.ingest.parser import PageDone, ParsedPage, parse_pdf
from app.models import Chunk, Document, DocumentStatus
from app.retrieval.bm25 import BM25Index
from app.vector_store import get_qdrant
from tests.helpers import HashEmbedder, build_running_header_pdf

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


def status_of(document_id: str) -> tuple[DocumentStatus, float]:
    with Session(get_engine()) as session:
        document = session.get(Document, document_id)
        assert document is not None
        return document.status, document.progress


class GatedEmbedder(HashEmbedder):
    """Records the stored progress of `watched` at each batch; waits for `gate` if one is set."""

    def __init__(self, watched: str, gate: threading.Event | None = None) -> None:
        self.watched, self.gate = watched, gate
        self.seen: list[float] = []
        self.started = threading.Event()

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        self.seen.append(status_of(self.watched)[1])
        self.started.set()
        if self.gate is not None:
            assert self.gate.wait(10), "the test never opened the gate"
        return super().embed_documents(texts)


def test_parse_milestones_weigh_a_scanned_page_by_its_ocr() -> None:
    text = indexer.parse_milestones([False, False, False])
    scanned = indexer.parse_milestones([True, True, True])
    mixed = indexer.parse_milestones([False, True, False])

    assert text == sorted(text)
    assert scanned == sorted(scanned)
    assert text[-1] < 0.15  # parsing text is quick: embedding is most of the work
    assert scanned[-1] > 0.8  # OCR is most of the work
    assert mixed[1] - mixed[0] > 10 * (mixed[2] - mixed[1])


def test_ingestion_reports_progress_page_by_page_then_batch_by_batch(
    fixture_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document_id = add_document(fixture_pdf)
    embedder = GatedEmbedder(document_id)
    monkeypatch.setattr(indexer, "get_embedder", lambda: embedder)
    monkeypatch.setenv("EMBED_BATCH_SIZE", "1")
    get_settings.cache_clear()
    parsed: list[float] = []

    def recording_parse(path: Path, on_page: PageDone | None = None) -> list[ParsedPage]:
        assert on_page is not None

        def after(page: ParsedPage) -> None:
            on_page(page)
            parsed.append(status_of(document_id)[1])

        return parse_pdf(path, ocr=lambda page: "", on_page=after)

    monkeypatch.setattr(indexer, "parse_pdf", recording_parse)

    ingest_document(document_id)

    milestones = indexer.parse_milestones([False, False, True])  # the fixture's page 3 is a scan
    status, progress = status_of(document_id)
    assert (status, progress) == (DocumentStatus.READY, 1.0)
    assert parsed == pytest.approx(milestones, abs=1e-3)
    assert len(embedder.seen) > 1
    assert embedder.seen[0] == pytest.approx(milestones[-1], abs=1e-3)
    assert embedder.seen == sorted(embedder.seen)
    assert embedder.seen[-1] < 1.0


def test_a_slow_embedding_queues_other_uploads_but_never_delays_a_deletion(
    fixture_pdf: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = [tmp_path / f"{name}.pdf" for name in ("slow", "next", "done")]
    for path in paths:
        shutil.copy(fixture_pdf, path)
    slow_id, next_id, done_id = (add_document(path, path.name) for path in paths)
    ingest_document(done_id)
    gate = threading.Event()
    embedder = GatedEmbedder(slow_id, gate)
    monkeypatch.setattr(indexer, "get_embedder", lambda: embedder)
    workers = [threading.Thread(target=ingest_document, args=(slow_id,))]
    workers[0].start()
    assert embedder.started.wait(10)
    workers.append(threading.Thread(target=ingest_document, args=(next_id,)))
    workers[1].start()

    workers[1].join(0.5)  # time to reach the lock, which it cannot take yet

    with Session(get_engine()) as session:
        done = session.get(Document, done_id)
        assert done is not None
        remove_document(session, done)  # would wait for the gate if it took the ingest lock
        assert session.get(Document, done_id) is None
    assert status_of(slow_id)[0] == DocumentStatus.PROCESSING
    assert status_of(next_id)[0] == DocumentStatus.QUEUED
    gate.set()
    for worker in workers:
        worker.join(10)
    assert [status_of(i)[0] for i in (slow_id, next_id)] == [DocumentStatus.READY] * 2


def test_ingest_records_the_running_headers(tmp_path: Path) -> None:
    document_id = add_document(build_running_header_pdf(tmp_path / "guide.pdf"), "guide.pdf")

    ingest_document(document_id)

    with Session(get_engine()) as session:
        document = session.get(Document, document_id)
    assert document is not None
    assert document.running_blocks == ["#", "nist sp #-#b-# july #"]
