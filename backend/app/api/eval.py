"""Evaluation endpoints: start a run of a named config, list runs, read per-question results."""

from collections.abc import Sequence
from typing import Annotated, Any, get_args

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from app.config import RetrievalMode, get_settings
from app.db import get_session
from app.models import EvalResult, EvalRun, EvalRunStatus, UtcDatetime
from eval.config import EvalConfig, config_names, load_config
from eval.metrics import passed
from eval.run import execute_run, start_run

router = APIRouter(prefix="/eval", tags=["eval"])
SessionDep = Annotated[Session, Depends(get_session)]


class EvalConfigInfo(BaseModel):
    name: str
    label: str
    description: str
    retrieval_mode: str
    chunk_size: int
    top_k: int
    # The config this one adds question restatement to (the chart draws it in that one's colour).
    restates: str | None = None


class StartRunRequest(BaseModel):
    config: str
    limit: int | None = Field(default=None, gt=0)
    retrieval_only: bool = False


class EvalRunSummary(BaseModel):
    id: str
    config_name: str
    config: dict[str, Any]
    status: EvalRunStatus
    error: str | None
    question_count: int
    completed_count: int
    metrics: dict[str, float | None]
    created_at: UtcDatetime
    finished_at: UtcDatetime | None


class EvalResultOut(BaseModel):
    question_id: str
    question: str
    answerable: bool
    wording: str
    expected_document: str | None
    expected_page: int | None
    retrieved: list[dict[str, Any]]
    hit: bool | None
    reciprocal_rank: float | None
    refused: bool | None
    answer: str | None
    correctness: float | None
    faithfulness: float | None
    judge_note: str | None
    latency_ms: int
    cost: float | None
    passed: bool | None


class EvalRunDetail(EvalRunSummary):
    results: list[EvalResultOut]


def summary(run: EvalRun) -> EvalRunSummary:
    return EvalRunSummary.model_validate(run, from_attributes=True)


def result_out(result: EvalResult) -> EvalResultOut:
    data = result.model_dump() | {"passed": passed(result)}
    return EvalResultOut.model_validate(data)


def display_order(config: EvalConfig) -> tuple[int, bool, int, int, bool]:
    """Simplest pipeline first (synonym expansion counts as a step), then larger chunks and
    rerank pools first; a config that restates questions right after the one it varies."""
    mode = get_args(RetrievalMode).index(config.retrieval_mode)
    size = (-config.chunk_size, -config.rerank_pool)
    return mode, config.synonyms, *size, bool(config.restate_model)


def pipeline_without_restating(config: EvalConfig) -> dict[str, Any]:
    return config.model_dump(exclude={"name", "label", "description", "restate_model"})


def restated_config(config: EvalConfig, configs: Sequence[EvalConfig]) -> str | None:
    """The config that is the same as `config` without restatement, if there is one."""
    if not config.restate_model:
        return None
    same = pipeline_without_restating(config)
    bases = (c for c in configs if not c.restate_model and pipeline_without_restating(c) == same)
    return next((c.name for c in bases), None)


@router.get("/configs")
def list_configs() -> list[EvalConfigInfo]:
    configs = sorted((load_config(name) for name in config_names()), key=display_order)
    return [
        EvalConfigInfo.model_validate(
            config.model_dump()
            | {"label": config.label or config.name, "restates": restated_config(config, configs)}
        )
        for config in configs
    ]


@router.post("/runs", status_code=status.HTTP_202_ACCEPTED)
def create_run(
    body: StartRunRequest, session: SessionDep, background_tasks: BackgroundTasks
) -> EvalRunSummary:
    if get_settings().demo_mode:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Evaluation runs are off in the demo.")
    if body.config not in config_names():
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No eval config named {body.config!r}.")
    running = session.exec(select(EvalRun).where(EvalRun.status == EvalRunStatus.RUNNING)).first()
    if running is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An evaluation is already running.")
    config = load_config(body.config)
    try:
        run_id, questions = start_run(config, body.limit, body.retrieval_only)
    except (OSError, ValueError) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, f"The test set can't be used: {exc}") from exc
    background_tasks.add_task(execute_run, run_id, config, questions)
    run = session.get(EvalRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "The run was not saved.")
    return summary(run)


@router.get("/runs")
def list_runs(session: SessionDep) -> list[EvalRunSummary]:
    runs = session.exec(select(EvalRun).order_by(col(EvalRun.created_at).desc())).all()
    return [summary(run) for run in runs]


@router.get("/runs/{run_id}")
def get_run(run_id: str, session: SessionDep) -> EvalRunDetail:
    run = session.get(EvalRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Eval run not found.")
    results = session.exec(
        select(EvalResult).where(EvalResult.run_id == run_id).order_by(col(EvalResult.id))
    ).all()
    return EvalRunDetail(
        **summary(run).model_dump(), results=[result_out(result) for result in results]
    )
