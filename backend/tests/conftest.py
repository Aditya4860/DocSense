"""Shared fixtures: every test gets its own storage dir and fresh cached singletons."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.ingest import indexer
from app.main import create_app
from app.retrieval import pipeline
from eval import index, restatements, run
from tests.helpers import (
    EVAL_QUESTIONS,
    FakeReranker,
    HashEmbedder,
    PieceTokenizer,
    build_fixture_pdf,
    reset_caches,
)


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setenv("QDRANT_URL", "")
    monkeypatch.setenv("LLM_MODEL", "")
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("WARM_MODELS", "false")
    monkeypatch.setenv("LOAD_SAMPLES_ON_STARTUP", "false")
    monkeypatch.setenv("RATE_LIMIT", "1000/minute")
    monkeypatch.setenv("CLIENT_IP_HEADER", "")
    monkeypatch.setenv("EVAL_REQUEST_INTERVAL", "0")  # a local .env may pace a free tier
    monkeypatch.setenv("SYNONYMS_FILE", "")  # tests that expand queries name their own list
    monkeypatch.setenv("RESTATE_MODEL", "")  # chat tests that restate questions turn it on
    monkeypatch.setattr(restatements, "CACHE_PATH", tmp_path / "restatements.jsonl")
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


@pytest.fixture
def samples(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The fixture PDF as the only sample, offline fake models, and two eval questions."""
    samples_dir = tmp_path / "samples"
    samples_dir.mkdir()
    build_fixture_pdf(samples_dir / "guide.pdf")
    monkeypatch.setenv("SAMPLES_DIR", str(samples_dir))
    get_settings.cache_clear()
    monkeypatch.setattr(index, "get_embedder", lambda model_name="": HashEmbedder())
    monkeypatch.setattr(index, "get_tokenizer", lambda model_name="": PieceTokenizer())
    monkeypatch.setattr(pipeline, "get_embedder", lambda model_name="": HashEmbedder())
    monkeypatch.setattr(pipeline, "get_reranker", FakeReranker)
    monkeypatch.setattr(run, "load_testset", lambda: list(EVAL_QUESTIONS))
