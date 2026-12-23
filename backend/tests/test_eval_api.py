import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.config import get_settings
from app.db import get_engine
from app.models import EvalRun

pytestmark = pytest.mark.usefixtures("samples")


def test_configs_are_listed_simplest_first(client: TestClient) -> None:
    configs = client.get("/eval/configs").json()
    names = [c["name"] for c in configs]

    assert names[:8] == [
        "vector",
        "hybrid_no_synonyms",
        "hybrid",
        "hybrid_restate",
        "hybrid_rerank_no_synonyms",
        "hybrid_rerank",
        "hybrid_rerank_restate",
        "hybrid_rerank_pool10",
    ]
    assert names.index("hybrid_rerank_chunk256") < names.index("hybrid_rerank_chunk128")
    assert configs[5]["label"] == "Hybrid + rerank"


def test_a_restating_config_names_the_config_it_restates(client: TestClient) -> None:
    restates = {c["name"]: c["restates"] for c in client.get("/eval/configs").json()}

    assert restates.pop("hybrid_restate") == "hybrid"
    assert restates.pop("hybrid_rerank_restate") == "hybrid_rerank"
    assert set(restates.values()) == {None}


def test_run_executes_in_the_background_and_reports_results(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RERANK_MIN_SCORE", "0.2")  # so retrieval alone declines u1
    get_settings.cache_clear()

    response = client.post("/eval/runs", json={"config": "hybrid_rerank", "retrieval_only": True})

    assert response.status_code == 202
    run_id = response.json()["id"]
    runs = client.get("/eval/runs").json()
    assert [(r["id"], r["status"], r["completed_count"]) for r in runs] == [(run_id, "done", 2)]
    assert runs[0]["metrics"]["hit_rate"] == 1.0
    detail = client.get(f"/eval/runs/{run_id}").json()
    by_id = {r["question_id"]: r for r in detail["results"]}
    assert by_id["q1"]["passed"] is True
    assert by_id["q1"]["retrieved"][0]["page"] == 2
    assert by_id["u1"]["passed"] is True


def test_limit_runs_a_subset(client: TestClient) -> None:
    response = client.post("/eval/runs", json={"config": "hybrid", "limit": 1})

    assert response.json()["question_count"] == 1


def test_unknown_config_is_404(client: TestClient) -> None:
    assert client.post("/eval/runs", json={"config": "../secrets"}).status_code == 404
    assert client.get("/eval/runs/missing").status_code == 404


def test_only_one_run_at_a_time(client: TestClient) -> None:
    with Session(get_engine()) as session:
        session.add(EvalRun(config_name="hybrid"))
        session.commit()

    response = client.post("/eval/runs", json={"config": "hybrid"})

    assert response.status_code == 409


def test_demo_mode_disables_runs(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_MODE", "true")
    get_settings.cache_clear()

    assert client.post("/eval/runs", json={"config": "hybrid"}).status_code == 403
