"""Run one evaluation config over the test set, store the results, print a comparison table.

    uv run python -m eval.run --config configs/hybrid_rerank.yaml [--limit 30] [--retrieval-only]

Answers go through the same retrieval, guardrail, prompt and citation code as the chat.
With embedded Qdrant (QDRANT_URL empty) stop the API first: one process can open the store.
"""

import argparse
import asyncio
import logging
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from sqlmodel import Session, col, delete, select

from app.answer.generator import clean_answer, is_not_covered, prompt_sources
from app.answer.guardrails import score_check_on, should_refuse
from app.config import get_settings
from app.db import get_engine, init_db
from app.llm.base import Usage, cost, get_llm
from app.llm.prompts import NOT_COVERED, answer_messages, format_sources
from app.models import EvalResult, EvalRun, EvalRunStatus, utcnow
from app.retrieval.pipeline import SearchSpace, query_vector, retrieve
from app.retrieval.synonyms import Synonyms, get_synonyms
from app.retrieval.vector import Candidate
from app.vector_store import close_qdrant
from eval.config import EvalConfig, load_config
from eval.index import ensure_index, sample_pdfs
from eval.llm_calls import PacedLLM, Pacer
from eval.metrics import PageRef, hit_at_k, judge_answer, reciprocal_rank, summarize
from eval.restatements import restatements
from eval.testset import EvalQuestion, load_testset, spread

logger = logging.getLogger(__name__)
ERROR_CHARS = 500


@dataclass(frozen=True)
class RunContext:
    config: EvalConfig
    space: SearchSpace
    llm: PacedLLM | None
    judge: PacedLLM | None
    min_score: float
    synonyms: Synonyms | None
    # Each question's restatement (configs with `restate_model`), by question text.
    restated: Mapping[str, str | None] = field(default_factory=dict)
    # Retrieval is CPU-bound: one question at a time, so concurrency doesn't skew its latency.
    retrieval_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def check_documents(questions: Sequence[EvalQuestion]) -> None:
    available = {pdf.name for pdf in sample_pdfs()}
    missing = {q.document for q in questions if q.document and q.document not in available}
    if missing:
        raise ValueError(f"Test questions refer to PDFs not in the samples: {sorted(missing)}")


def create_run(config: EvalConfig, questions: Sequence[EvalQuestion], retrieval_only: bool) -> str:
    settings = get_settings()
    llm = None if retrieval_only or config.llm is None else config.llm or settings.llm_model
    synonyms = config.synonyms and get_synonyms() is not None
    stored = config.model_dump() | {
        "llm": llm,
        "judge": settings.judge_model or llm,
        "synonyms": synonyms,
    }
    run = EvalRun(config_name=config.name, config=stored, question_count=len(questions))
    with Session(get_engine()) as session:
        session.add(run)
        session.commit()
        return run.id


def build_context(run: EvalRun, config: EvalConfig, rebuild: bool) -> RunContext:
    settings = get_settings()
    space = ensure_index(config, sample_pdfs(), rebuild)
    # Every run embeds its questions afresh, so a config run second doesn't time cache hits.
    query_vector.cache_clear()
    synonyms = get_synonyms() if config.synonyms else None
    model, judge_model = run.config.get("llm"), run.config.get("judge")
    if not model:
        return RunContext(config, space, None, None, settings.rerank_min_score, synonyms)
    pacer = Pacer(settings.eval_request_interval)
    llm = PacedLLM(get_llm(model), pacer)
    judge = PacedLLM(get_llm(judge_model or model), pacer)
    return RunContext(config, space, llm, judge, settings.rerank_min_score, synonyms)


def retrieval_result(
    run_id: str, question: EvalQuestion, candidates: Sequence[Candidate], k: int
) -> EvalResult:
    retrieved = [PageRef(c.document_name, c.page) for c in candidates]
    expected = None
    if question.document and question.page:
        expected = PageRef(question.document, question.page)
    return EvalResult(
        run_id=run_id,
        question_id=question.id,
        question=question.question,
        answerable=question.answerable,
        wording=question.wording,
        expected_document=question.document,
        expected_page=question.page,
        retrieved=[
            {"document": c.document_name, "page": c.page, "score": round(c.score, 4)}
            for c in candidates
        ],
        hit=None if expected is None else hit_at_k(retrieved, expected, k),
        reciprocal_rank=None if expected is None else reciprocal_rank(retrieved, expected),
    )


async def generate(
    llm: PacedLLM, question: str, candidates: Sequence[Candidate], refused: bool, usage: Usage
) -> tuple[str, float]:
    """The answer the chat would give, and the seconds the LLM took to write it."""
    if refused:
        return NOT_COVERED, 0.0
    messages = answer_messages(question, prompt_sources(candidates))
    reply, seconds = await llm.ask_timed(messages, usage)
    return clean_answer(reply, len(candidates)), seconds


async def grade(
    judge: PacedLLM, question: EvalQuestion, candidates: Sequence[Candidate], result: EvalResult
) -> None:
    if not question.answerable or result.answer is None:
        return
    if result.refused:
        result.correctness = 0.0
        return
    sources = format_sources(prompt_sources(candidates))
    verdict = await judge_answer(
        judge, question.question, question.answer or "", sources, result.answer, Usage()
    )
    if verdict is None:
        result.judge_note = "The judge's reply could not be read."
        return
    result.correctness = verdict.correctness / 2
    result.faithfulness = verdict.faithfulness / 2
    result.judge_note = verdict.reason


async def evaluate(run_id: str, question: EvalQuestion, ctx: RunContext) -> EvalResult:
    mode, top_k, pool = ctx.config.retrieval_mode, ctx.config.top_k, ctx.config.rerank_pool
    async with ctx.retrieval_lock:
        started = time.perf_counter()
        restated = ctx.restated.get(question.question)
        candidates = await asyncio.to_thread(
            retrieve, ctx.space, question.question, mode, top_k, None, pool, ctx.synonyms, restated
        )
        seconds = time.perf_counter() - started
    result = retrieval_result(run_id, question, candidates, top_k)
    refused = should_refuse(mode, [c.score for c in candidates], ctx.min_score)
    if ctx.llm is None or ctx.judge is None:
        result.refused = refused if score_check_on(mode, ctx.min_score) else None
    else:
        usage = Usage()
        answer, llm_seconds = await generate(ctx.llm, question.question, candidates, refused, usage)
        seconds += llm_seconds
        result.answer, result.refused = answer, is_not_covered(answer)
        result.input_tokens, result.output_tokens = usage.input_tokens, usage.output_tokens
        result.cost = cost(usage, get_settings())
        await grade(ctx.judge, question, candidates, result)
    result.latency_ms = round(seconds * 1000)
    return result


def save_result(run_id: str, result: EvalResult) -> None:
    with Session(get_engine()) as session:
        run = session.get(EvalRun, run_id)
        if run is None:
            raise LookupError(f"Eval run {run_id} was deleted")
        run.completed_count += 1
        session.add_all([result, run])
        session.commit()


def finish_run(run_id: str, error: str | None = None) -> EvalRun:
    with Session(get_engine()) as session:
        run = session.get(EvalRun, run_id)
        if run is None:
            raise LookupError(f"Eval run {run_id} was deleted")
        results = session.exec(select(EvalResult).where(EvalResult.run_id == run_id)).all()
        run.metrics = summarize(results)
        run.status = EvalRunStatus.FAILED if error else EvalRunStatus.DONE
        run.error, run.finished_at = error, utcnow()
        session.add(run)
        session.commit()
        session.refresh(run)
        return run


async def restate_all(model: str, questions: Sequence[EvalQuestion]) -> dict[str, str | None]:
    llm = PacedLLM(get_llm(model), Pacer(get_settings().eval_request_interval))
    return await restatements(llm, [question.question for question in questions])


async def evaluate_all(run_id: str, questions: Sequence[EvalQuestion], ctx: RunContext) -> None:
    """Up to EVAL_CONCURRENCY questions at once (LLM calls wait on network, not CPU)."""
    slots = asyncio.Semaphore(get_settings().eval_concurrency)

    async def one(question: EvalQuestion) -> None:
        async with slots:
            result = await evaluate(run_id, question, ctx)
        save_result(run_id, result)

    async with asyncio.TaskGroup() as group:
        for question in questions:
            group.create_task(one(question))


async def execute_run(
    run_id: str, config: EvalConfig, questions: Sequence[EvalQuestion], rebuild: bool = False
) -> EvalRun:
    """Evaluate every question, saving as it goes; a failure ends the run with its message."""
    try:
        with Session(get_engine()) as session:
            run = session.get(EvalRun, run_id)
        if run is None:
            raise LookupError(f"Eval run {run_id} was deleted")
        ctx = await asyncio.to_thread(build_context, run, config, rebuild)
        if config.restate_model:
            ctx = replace(ctx, restated=await restate_all(config.restate_model, questions))
        await evaluate_all(run_id, questions, ctx)
    except Exception as exc:
        logger.exception("Eval run %s failed", run_id)
        return finish_run(run_id, error_text(exc))
    return finish_run(run_id)


def error_text(exc: BaseException) -> str:
    """One line for the run's error; a task group's failure is reported by its first cause."""
    if isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        return error_text(exc.exceptions[0])
    return f"{type(exc).__name__}: {exc}"[:ERROR_CHARS]


def start_run(
    config: EvalConfig, limit: int | None, retrieval_only: bool
) -> tuple[str, list[EvalQuestion]]:
    questions = spread(load_testset(), limit)
    check_documents(questions)
    return create_run(config, questions, retrieval_only), questions


def fail_interrupted_runs() -> None:
    """Runs left 'running' by a stopped process can't finish: mark them failed."""
    with Session(get_engine()) as session:
        stale = session.exec(select(EvalRun).where(EvalRun.status == EvalRunStatus.RUNNING))
        for run in stale.all():
            run.status, run.error, run.finished_at = EvalRunStatus.FAILED, "Interrupted", utcnow()
            session.add(run)
        session.commit()


def delete_run(run_id: str) -> None:
    with Session(get_engine()) as session:
        session.exec(delete(EvalResult).where(col(EvalResult.run_id) == run_id))
        session.exec(delete(EvalRun).where(col(EvalRun.id) == run_id))
        session.commit()


def latest_runs_per_config() -> list[EvalRun]:
    with Session(get_engine()) as session:
        runs = session.exec(
            select(EvalRun)
            .where(EvalRun.status == EvalRunStatus.DONE)
            .order_by(col(EvalRun.created_at).desc())
        ).all()
    latest: dict[str, EvalRun] = {}
    for run in runs:
        latest.setdefault(run.config_name, run)
    return sorted(latest.values(), key=lambda run: run.config_name)


def fmt(value: float | None, scale: float = 1.0, digits: int = 3) -> str:
    return "-" if value is None else f"{value * scale:.{digits}f}"


def markdown_table(runs: Sequence[EvalRun]) -> str:
    rows = [
        "| Config | Questions | Hit@k | MRR | Refusal acc. | Faithfulness | Correctness "
        "| p50 s | p95 s | Cost/q |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for run in runs:
        m = run.metrics
        rows.append(
            f"| {run.config_name} | {run.question_count} | {fmt(m.get('hit_rate'))} "
            f"| {fmt(m.get('mrr'))} | {fmt(m.get('refusal_accuracy'))} "
            f"| {fmt(m.get('faithfulness'))} | {fmt(m.get('correctness'))} "
            f"| {fmt(m.get('latency_p50_ms'), 0.001, 2)} "
            f"| {fmt(m.get('latency_p95_ms'), 0.001, 2)} "
            f"| {fmt(m.get('cost_per_question'), 1.0, 5)} |"
        )
    return "\n".join(rows)


async def run_config(
    name_or_path: str, limit: int | None, retrieval_only: bool, rebuild: bool = False
) -> EvalRun:
    init_db()
    config = load_config(name_or_path)
    run_id, questions = start_run(config, limit, retrieval_only)
    print(f"Run {run_id}: {config.name} on {len(questions)} questions")
    return await execute_run(run_id, config, questions, rebuild)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate one config over the test set.")
    parser.add_argument("--config", required=True, help="name or path, e.g. configs/hybrid.yaml")
    parser.add_argument("--limit", type=int, help="evenly spaced subset of this many questions")
    parser.add_argument("--retrieval-only", action="store_true", help="skip the LLM and judge")
    parser.add_argument("--rebuild-index", action="store_true", help="re-index the samples")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        run = asyncio.run(
            run_config(args.config, args.limit, args.retrieval_only, args.rebuild_index)
        )
        print(markdown_table(latest_runs_per_config()))
    finally:
        close_qdrant()
    if run.status == EvalRunStatus.FAILED:
        raise SystemExit(f"Run failed: {run.error}")


if __name__ == "__main__":
    main()
