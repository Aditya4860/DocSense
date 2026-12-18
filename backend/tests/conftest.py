"""Shared fixtures: every test gets its own storage dir and fresh cached singletons."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.ingest import indexer
from app.main import create_app
from app.retrieval import pipeline
from tests.helpers import HashEmbedder, PieceTokenizer, build_fixture_pdf, reset_caches


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setenv("QDRANT_URL", "")
    monkeypatch.setenv("LLM_MODEL", "")
    monkeypatch.setenv("DEMO_MODE", "false")
    reset_caches()
    yield
    reset_caches()


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def fixture_pdf(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_fixture_pdf(tmp_path_factory.mktemp("pdf") / "fixture.pdf")


@pytest.fixture
def fake_models(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace the embedding model and its tokenizer with fast, offline fakes."""
    monkeypatch.setattr(indexer, "get_embedder", lambda model_name="": HashEmbedder())
    monkeypatch.setattr(pipeline, "get_embedder", lambda model_name="": HashEmbedder())
    monkeypatch.setattr(indexer, "get_tokenizer", lambda model_name="": PieceTokenizer())
