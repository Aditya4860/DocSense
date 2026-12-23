from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import pytest
from sqlmodel import Session, select

from app.config import get_settings
from app.db import get_engine, init_db
from app.llm.base import ChatMessage, Usage
from app.models import EvalResult, EvalRun, EvalRunStatus
from app.retrieval import pipeline
from app.retrieval.pipeline import SearchSpace
from eval import index, run
from eval.config import EvalConfig, load_config
from eval.metrics import JUDGE_SYSTEM_PROMPT
from tests.helpers import EVAL_QUESTIONS, FakeLLM, FakeReranker, reset_caches

VERDICT = '{"correctness": 2, "faithfulness": 1, "reason": "Supported except one detail."}'


class GradingLLM(FakeLLM):
    """Answers questions with the canned answer and grades with a canned verdict."""

    def __init__(self, verdict: str = VERDICT) -> None:
        super().__init__()
        self.verdict = verdict

    async def stream(self, messages: Sequence[ChatMessage], usage: Usage) -> AsyncIterator[str]:
        self.calls.append(list(messages))
        yield self.verdict if messages[0].content == JUDGE_SYSTEM_PROMPT else self.answer
        usage.record(100, 20)


@pytest.fixture(autouse=True)
def score_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """Most tests here cover the reranker-score refusal, which is off by default."""
    monkeypatch.setenv("RERANK_MIN_SCORE", "0.2")
    get_settings.cache_clear()


@pytest.fixture
def llm(monkeypatch: pytest.MonkeyPatch) -> GradingLLM:
    fake = GradingLLM()
    monkeypatch.setenv("LLM_MODEL", "fake-model")
    get_settings.cache_clear()
    monkeypatch.setattr(run, "get_llm", lambda model="": fake)
    return fake


def stored_results(run_id: str) -> dict[str, EvalResult]:
    with Session(get_engine()) as session:
        rows = session.exec(select(EvalResult).where(EvalResult.run_id == run_id)).all()
        return {row.question_id: row for row in rows}


@pytest.mark.usefixtures("samples")
async def test_retrieval_only_run_scores_pages_and_guardrail_refusals() -> None:
    result = await run.run_config("hybrid_rerank", None, retrieval_only=True)

    assert result.status == EvalRunStatus.DONE
    assert result.completed_count == 2
    assert result.config["llm"] is None
    assert result.metrics["hit_rate"] == 1.0
    assert result.metrics["mrr"] == 1.0
    assert result.metrics["refusal_accuracy"] == 1.0
    assert result.metrics["correctness"] is None
    rows = stored_results(result.id)
    top = rows["q1"].retrieved[0]
    assert (top["document"], top["page"]) == ("guide.pdf", 2)
    assert rows["u1"].refused is True


@pytest.mark.usefixtures("samples")
async def test_without_a_threshold_a_retrieval_only_run_makes_no_refusal_decision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RERANK_MIN_SCORE", "0")
    get_settings.cache_clear()

    result = await run.run_config("hybrid_rerank", None, retrieval_only=True)

    assert result.metrics["refusal_accuracy"] is None
    assert stored_results(result.id)["u1"].refused is None


@pytest.mark.usefixtures("samples")
async def test_each_result_keeps_its_question_wording(monkeypatch: pytest.MonkeyPatch) -> None:
    original = EVAL_QUESTIONS[0]
    update = {"id": "e1", "question": "how long must a password be", "rewords": original.id}
    everyday = original.model_copy(update=update | {"wording": "everyday"})
    monkeypatch.setattr(run, "load_testset", lambda: [original, everyday])

    result = await run.run_config("hybrid_rerank", None, retrieval_only=True)

    rows = stored_results(result.id)
    assert (rows["q1"].wording, rows["e1"].wording) == ("document", "everyday")
    assert result.metrics["hit_rate_everyday"] == float(bool(rows["e1"].hit))


@pytest.mark.usefixtures("samples")
@pytest.mark.parametrize(
    ("config", "list_set", "expanded"),
    [
        ("hybrid_rerank", True, True),
        ("hybrid_rerank_no_synonyms", True, False),
        ("hybrid_rerank", False, False),
    ],
)
async def test_a_run_expands_queries_when_a_list_is_set_and_its_config_allows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, config: str, list_set: bool, expanded: bool
) -> None:
    if list_set:
        (tmp_path / "list.yaml").write_text("minimum length: [how short]\n", encoding="utf-8")
        monkeypatch.setenv("SYNONYMS_FILE", str(tmp_path / "list.yaml"))
        reset_caches()
    reranker = FakeReranker()
    monkeypatch.setattr(pipeline, "get_reranker", lambda: reranker)
    question = EVAL_QUESTIONS[0].model_copy(update={"question": "how short can a password be"})
    monkeypatch.setattr(run, "load_testset", lambda: [question])

    result = await run.run_config(config, None, retrieval_only=True)

    assert result.config["synonyms"] is expanded
    added = " minimum length" if expanded else ""
    assert reranker.queries == [f"how short can a password be{added}"]


@pytest.mark.usefixtures("samples")
async def test_a_restating_config_searches_with_each_questions_restatement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    restater = FakeLLM("What is the minimum length of a memorized secret?")
    monkeypatch.setattr(run, "get_llm", lambda model="": restater)
    reranker = FakeReranker()
    monkeypatch.setattr(pipeline, "get_reranker", lambda: reranker)
    question = EVAL_QUESTIONS[0]
    monkeypatch.setattr(run, "load_testset", lambda: [question])

    result = await run.run_config("hybrid_rerank_restate", None, retrieval_only=True)

    assert result.status == EvalRunStatus.DONE
    assert result.config["restate_model"] == "openai/gpt-oss-20b"
    assert len(restater.calls) == 1
    assert reranker.queries == [
        f"{question.question} What is the minimum length of a memorized secret?"
    ]


@pytest.mark.usefixtures("samples")
async def test_vector_mode_without_llm_makes_no_refusal_decision() -> None:
    result = await run.run_config("vector", None, retrieval_only=True)

    assert result.metrics["refusal_accuracy"] is None
    assert stored_results(result.id)["u1"].refused is None


@pytest.mark.usefixtures("samples")
async def test_llm_run_answers_like_the_chat_and_is_judged(llm: GradingLLM) -> None:
    result = await run.run_config("hybrid_rerank", None, retrieval_only=False)

    assert result.status == EvalRunStatus.DONE
    assert result.config["llm"] == "fake-model"
    assert len(llm.calls) == 2, "one answer and one judgement; the refusal skips the LLM"
    rows = stored_results(result.id)
    assert rows["q1"].answer == llm.answer
    assert (rows["q1"].correctness, rows["q1"].faithfulness) == (1.0, 0.5)
    assert rows["q1"].judge_note == "Supported except one detail."
    assert rows["q1"].input_tokens == 100
    assert rows["u1"].answer == "The selected documents don't cover this."
    assert result.metrics["refusal_accuracy"] == 1.0
    assert result.metrics["faithfulness"] == 0.5


@pytest.mark.usefixtures("samples")
async def test_concurrent_run_evaluates_every_question(
    llm: GradingLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EVAL_CONCURRENCY", "2")
    get_settings.cache_clear()

    result = await run.run_config("hybrid_rerank", None, retrieval_only=False)

    assert result.status == EvalRunStatus.DONE
    assert set(stored_results(result.id)) == {"q1", "u1"}
    assert result.metrics["refusal_accuracy"] == 1.0


@pytest.mark.usefixtures("samples")
async def test_unreadable_verdict_leaves_the_answer_ungraded(llm: GradingLLM) -> None:
    llm.verdict = "I think it is fine."

    result = await run.run_config("hybrid_rerank", 1, retrieval_only=False)

    row = stored_results(result.id)["q1"]
    assert row.correctness is None
    assert row.judge_note == "The judge's reply could not be read."


@pytest.mark.usefixtures("samples")
async def test_a_failing_step_ends_the_run_with_its_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object) -> None:
        raise RuntimeError("index offline")

    monkeypatch.setattr(run, "retrieve", broken)

    result = await run.run_config("hybrid", None, retrieval_only=True)

    assert result.status == EvalRunStatus.FAILED
    assert result.error == "RuntimeError: index offline"


@pytest.mark.usefixtures("samples")
def test_questions_about_missing_pdfs_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    stray = EVAL_QUESTIONS[0].model_copy(update={"document": "other.pdf"})
    monkeypatch.setattr(run, "load_testset", lambda: [stray])

    with pytest.raises(ValueError, match=r"other\.pdf"):
        run.start_run(load_config("hybrid"), None, retrieval_only=True)


@pytest.mark.usefixtures("samples")
def test_index_is_built_once_per_config(monkeypatch: pytest.MonkeyPatch) -> None:
    builds: list[str] = []
    original = index.build_index

    def counting_build(space: SearchSpace, config: EvalConfig, pdfs: Sequence[Path]) -> None:
        builds.append(space.collection)
        original(space, config, pdfs)

    monkeypatch.setattr(index, "build_index", counting_build)
    config = load_config("hybrid")

    first = index.ensure_index(config, index.sample_pdfs())
    index.ensure_index(config, index.sample_pdfs())
    index.ensure_index(load_config("hybrid_rerank_chunk256"), index.sample_pdfs())

    assert builds == [first.collection, "eval_baai-bge-small-en-v1-5_256_32"]


@pytest.mark.usefixtures("samples")
async def test_table_shows_the_latest_finished_run_of_each_config() -> None:
    await run.run_config("hybrid", None, retrieval_only=True)
    latest = await run.run_config("hybrid", None, retrieval_only=True)
    await run.run_config("vector", None, retrieval_only=True)

    runs = run.latest_runs_per_config()
    table = run.markdown_table(runs)

    assert [r.config_name for r in runs] == ["hybrid", "vector"]
    assert runs[0].id == latest.id
    assert "| hybrid | 2 | 1.000 |" in table


def test_interrupted_runs_are_marked_failed() -> None:
    init_db()
    with Session(get_engine()) as session:
        session.add(EvalRun(id="stale", config_name="hybrid"))
        session.commit()

    run.fail_interrupted_runs()

    with Session(get_engine()) as session:
        stale = session.get(EvalRun, "stale")
        assert stale is not None
        assert (stale.status, stale.error) == (EvalRunStatus.FAILED, "Interrupted")
