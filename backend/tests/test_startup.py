from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app import main
from app.config import get_settings
from app.db import get_engine, init_db
from app.ingest.load_samples import sample_document_id
from app.ingest.startup import resume_ingestion
from app.models import Document, DocumentStatus

pytestmark = pytest.mark.usefixtures("fake_models")


def add_document(path: Path, status: DocumentStatus, is_sample: bool = False) -> str:
    init_db()
    with Session(get_engine()) as session:
        document = Document(
            name=path.name,
            file_path=str(path),
            size_bytes=path.stat().st_size,
            status=status,
            is_sample=is_sample,
        )
        session.add(document)
        session.commit()
        return document.id


def stored(document_id: str) -> Document:
    with Session(get_engine()) as session:
        document = session.get(Document, document_id)
        assert document is not None
        return document


def resume_and_wait(include_samples: bool) -> None:
    thread = resume_ingestion(include_samples)
    assert thread is not None, "expected work to resume"
    thread.join(timeout=60)
    assert not thread.is_alive()


def test_documents_interrupted_by_a_restart_are_ingested_again(fixture_pdf: Path) -> None:
    interrupted = add_document(fixture_pdf, DocumentStatus.PROCESSING)
    failed_upload = add_document(fixture_pdf, DocumentStatus.FAILED)

    resume_and_wait(include_samples=False)

    assert stored(interrupted).status == DocumentStatus.READY
    assert stored(failed_upload).status == DocumentStatus.FAILED, "uploads are not retried"


def test_nothing_to_resume_starts_no_thread() -> None:
    init_db()
    assert resume_ingestion(include_samples=False) is None


@pytest.mark.usefixtures("samples")
def test_samples_load_once_under_stable_ids() -> None:
    init_db()
    resume_and_wait(include_samples=True)

    document = stored(sample_document_id("guide.pdf"))
    assert (document.status, document.is_sample) == (DocumentStatus.READY, True)
    assert resume_ingestion(include_samples=True) is None, "already loaded"


@pytest.mark.usefixtures("samples")
def test_a_failed_sample_is_retried() -> None:
    init_db()
    resume_and_wait(include_samples=True)
    document_id = sample_document_id("guide.pdf")
    with Session(get_engine()) as session:
        document = session.get(Document, document_id)
        assert document is not None
        document.status = DocumentStatus.FAILED
        session.add(document)
        session.commit()

    resume_and_wait(include_samples=True)

    assert stored(document_id).status == DocumentStatus.READY


def test_startup_warms_the_models_when_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(main, "warm_up", lambda: calls.append("warm"))
    monkeypatch.setenv("WARM_MODELS", "true")
    get_settings.cache_clear()

    with TestClient(main.create_app()):
        assert calls == ["warm"]
