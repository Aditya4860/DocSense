import pytest
from fastapi.testclient import TestClient

from app.api import health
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
        "max_upload_pages": 0,
        "visitor_max_documents": 3,
        "visitor_ttl_minutes": 120,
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


def test_cors_lets_the_frontend_send_its_visitor_id(client: TestClient) -> None:
    response = client.options(
        "/documents",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-visitor-id",
        },
    )

    assert response.status_code == 200
    assert "x-visitor-id" in response.headers["access-control-allow-headers"].lower()


def test_liveness_answers_without_asking_the_llm_provider(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail() -> str:
        raise AssertionError("the LLM provider was contacted")

    monkeypatch.setattr(health, "llm_state", fail)

    assert client.get("/health/live").json() == {"status": "ok"}
