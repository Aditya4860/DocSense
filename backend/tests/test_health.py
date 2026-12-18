import pytest
from fastapi.testclient import TestClient

from tests.helpers import reset_caches


def test_health_reports_ok_with_embedded_qdrant(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "qdrant": "ok",
        "llm": "not_configured",
        "demo_mode": False,
        "max_upload_mb": 20,
    }


def test_health_reports_unreachable_qdrant(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("QDRANT_URL", "http://127.0.0.1:9")
    reset_caches()

    assert client.get("/health").json()["qdrant"] == "unreachable"


def test_cors_allows_frontend_origin(client: TestClient) -> None:
    response = client.get("/health", headers={"Origin": "http://localhost:3000"})

    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
