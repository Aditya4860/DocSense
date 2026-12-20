import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlmodel import Session, select

from app.db import get_engine, init_db
from app.models import EvalResult, EvalRun, EvalRunStatus
from eval.snapshot import export_runs, import_runs
from tests.helpers import reset_caches


def add_run(config_name: str, day: int, status: EvalRunStatus = EvalRunStatus.DONE) -> str:
    run = EvalRun(
        config_name=config_name,
        config={"mode": config_name},
        status=status,
        question_count=1,
        completed_count=1,
        metrics={"hit_rate": 0.9, "correctness": None},
        created_at=datetime(2026, 12, day, tzinfo=UTC),
        finished_at=datetime(2026, 12, day, 1, tzinfo=UTC),
    )
    result = EvalResult(
        run_id=run.id,
        question_id="q1",
        question="What is the minimum password length?",
        answerable=True,
        expected_document="sp800-63b.pdf",
        expected_page=25,
        retrieved=[{"document": "sp800-63b.pdf", "page": 25, "score": 0.9}],
        hit=True,
        reciprocal_rank=1.0,
        latency_ms=120,
    )
    with Session(get_engine()) as session:
        session.add(run)
        session.add(result)
        session.commit()
        return run.id


def use_fresh_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "other"))
    reset_caches()


@pytest.fixture
def snapshot_path(tmp_path: Path) -> Path:
    init_db()
    return tmp_path / "snapshot.json"


def test_export_defaults_to_the_latest_finished_run_of_each_config(snapshot_path: Path) -> None:
    add_run("hybrid", day=1)
    newer = add_run("hybrid", day=2)
    add_run("hybrid", day=3, status=EvalRunStatus.FAILED)
    vector = add_run("vector", day=1)

    assert export_runs(snapshot_path) == 2

    runs = json.loads(snapshot_path.read_text(encoding="utf-8"))["runs"]
    assert {run["id"] for run in runs} == {newer, vector}
    assert all(len(run["results"]) == 1 and "id" not in run["results"][0] for run in runs)


def test_import_restores_runs_and_results_in_another_database(
    snapshot_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id = add_run("hybrid_rerank", day=5)
    export_runs(snapshot_path, [run_id])
    use_fresh_database(tmp_path, monkeypatch)

    assert import_runs(snapshot_path) == 1

    with Session(get_engine()) as session:
        run = session.get(EvalRun, run_id)
        results = session.exec(select(EvalResult)).all()
    assert run is not None
    assert (run.status, run.metrics, run.created_at.day) == (
        EvalRunStatus.DONE,
        {"hit_rate": 0.9, "correctness": None},
        5,
    )
    assert [(r.question_id, r.retrieved[0]["page"], r.hit) for r in results] == [("q1", 25, True)]


def test_importing_twice_adds_nothing_the_second_time(snapshot_path: Path) -> None:
    add_run("hybrid", day=1)
    export_runs(snapshot_path)

    assert import_runs(snapshot_path) == 0


def test_export_names_runs_that_do_not_exist(snapshot_path: Path) -> None:
    with pytest.raises(SystemExit, match="No such runs: nope"):
        export_runs(snapshot_path, ["nope"])
