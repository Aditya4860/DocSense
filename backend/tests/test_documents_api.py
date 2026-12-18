from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from tests.helpers import reset_caches

pytestmark = pytest.mark.usefixtures("fake_models")


def upload(client: TestClient, name: str, content: bytes) -> dict[str, object]:
    response = client.post("/documents", files=[("files", (name, content, "application/pdf"))])
    return {"status_code": response.status_code, "body": response.json()}


def test_upload_is_ingested_in_background_and_listed_ready(
    client: TestClient, fixture_pdf: Path
) -> None:
    result = upload(client, "guide.pdf", fixture_pdf.read_bytes())

    assert result["status_code"] == 202
    listed = client.get("/documents").json()
    assert len(listed) == 1
    assert listed[0]["name"] == "guide.pdf"
    assert listed[0]["status"] == "ready"
    assert listed[0]["page_count"] == 3
    assert listed[0]["chunk_count"] > 0
    assert listed[0]["created_at"].endswith("Z")


def test_serves_the_pdf_inline(client: TestClient, fixture_pdf: Path) -> None:
    document_id = client.post(
        "/documents", files=[("files", ("guide.pdf", fixture_pdf.read_bytes(), "application/pdf"))]
    ).json()[0]["id"]

    response = client.get(f"/documents/{document_id}/file")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline")
    assert response.content == fixture_pdf.read_bytes()


def test_rejects_non_pdf_files(client: TestClient) -> None:
    assert upload(client, "notes.txt", b"hello")["status_code"] == 415
    assert upload(client, "fake.pdf", b"not really a pdf")["status_code"] == 415
    assert client.get("/documents").json() == []


def test_rejects_files_over_the_size_limit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MAX_UPLOAD_MB", "1")
    reset_caches()

    result = upload(client, "big.pdf", b"%PDF-" + b"0" * (1024 * 1024))

    assert result["status_code"] == 413
    assert result["body"] == {"detail": "big.pdf is larger than 1 MB."}


def test_delete_removes_document_and_file(client: TestClient, fixture_pdf: Path) -> None:
    document_id = client.post(
        "/documents", files=[("files", ("guide.pdf", fixture_pdf.read_bytes(), "application/pdf"))]
    ).json()[0]["id"]

    assert client.delete(f"/documents/{document_id}").status_code == 204
    assert client.get("/documents").json() == []
    assert client.get(f"/documents/{document_id}/file").status_code == 404
    assert client.delete(f"/documents/{document_id}").status_code == 404


def test_demo_mode_keeps_the_library_to_the_samples(
    client: TestClient, fixture_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = [("files", ("guide.pdf", fixture_pdf.read_bytes(), "application/pdf"))]
    document_id = client.post("/documents", files=files).json()[0]["id"]
    monkeypatch.setenv("DEMO_MODE", "true")
    get_settings.cache_clear()

    blocked = upload(client, "more.pdf", fixture_pdf.read_bytes())
    assert blocked["status_code"] == 403
    assert client.delete(f"/documents/{document_id}").status_code == 403
    assert [d["name"] for d in client.get("/documents").json()] == ["guide.pdf"]
