"""Shared fixtures: every test gets its own storage dir and fresh cached singletons."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.helpers import reset_caches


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
