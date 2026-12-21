import pytest

from app.llm.base import Usage
from app.models import EvalResult
from eval.llm_calls import PacedLLM, Pacer
from eval.metrics import (
    PageRef,
    hit_at_k,
    judge_answer,
    mean,
    passed,
    percentile,
    reciprocal_rank,
    refusal_correct,
    summarize,
)
from tests.helpers import FakeLLM

EXPECTED = PageRef("a.pdf", 3)
RETRIEVED = [PageRef("a.pdf", 1), PageRef("b.pdf", 3), PageRef("a.pdf", 3), PageRef("a.pdf", 3)]


def result(**fields: object) -> EvalResult:
    defaults: dict[str, object] = {"run_id": "r", "question_id": "q", "question": "?"}
    return EvalResult.model_validate(defaults | {"answerable": True} | fields)


def test_hit_at_k_needs_the_expected_page_within_k() -> None:
    assert hit_at_k(RETRIEVED, EXPECTED, 3)
    assert not hit_at_k(RETRIEVED, EXPECTED, 2)
    assert not hit_at_k([], EXPECTED, 5)


def test_reciprocal_rank_uses_the_first_hit() -> None:
    assert reciprocal_rank(RETRIEVED, EXPECTED) == pytest.approx(1 / 3)
    assert reciprocal_rank(RETRIEVED[:2], EXPECTED) == 0.0


def test_percentile_interpolates_like_numpy() -> None:
    assert percentile([10, 20, 30, 40], 50) == 25
    assert percentile([10, 20, 30, 40], 95) == pytest.approx(38.5)
    assert percentile([7], 95) == 7
    assert percentile([], 50) is None


def test_mean_ignores_missing_values() -> None:
    assert mean([1.0, None, 0.0]) == 0.5
    assert mean([None]) is None


def test_refusal_is_correct_only_for_unanswerable_questions() -> None:
    assert refusal_correct(result(answerable=False, refused=True)) is True
    assert refusal_correct(result(answerable=True, refused=True)) is False
    assert refusal_correct(result(answerable=True, refused=False)) is True
    assert refusal_correct(result(answerable=True)) is None


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"hit": True, "refused": False, "correctness": 1.0}, True),
        ({"hit": True, "refused": False, "correctness": 0.0}, False),
        ({"hit": True}, True),
        ({"hit": False, "refused": False, "correctness": 1.0}, False),
        ({"hit": True, "refused": True, "correctness": 0.0}, False),
        ({"answerable": False, "refused": True}, True),
        ({"answerable": False, "refused": False}, False),
        ({"answerable": False}, None),
    ],
)
def test_passed(fields: dict[str, object], expected: bool | None) -> None:
    assert passed(result(**fields)) is expected


def test_summarize_scores_each_metric_over_its_own_questions() -> None:
    results = [
        result(hit=True, reciprocal_rank=1.0, refused=False, correctness=1.0, faithfulness=1.0),
        result(hit=False, reciprocal_rank=0.0, refused=False, correctness=0.5, faithfulness=0.5),
        result(answerable=False, refused=True, latency_ms=300, cost=0.002),
        result(answerable=False, refused=False, faithfulness=0.0, latency_ms=100, cost=0.004),
    ]

    metrics = summarize(results)

    assert metrics["hit_rate"] == 0.5
    assert metrics["mrr"] == 0.5
    assert metrics["refusal_accuracy"] == 0.75
    assert metrics["faithfulness"] == 0.5
    assert metrics["correctness"] == 0.75
    assert metrics["latency_p50_ms"] == 50
    assert metrics["cost_per_question"] == pytest.approx(0.003)
    assert metrics["hit_rate_everyday"] is None


def test_everyday_wording_gets_its_own_hit_rate() -> None:
    results = [
        result(hit=True, reciprocal_rank=1.0),
        result(hit=False, reciprocal_rank=0.0, wording="everyday"),
        result(hit=True, reciprocal_rank=0.5, wording="everyday"),
        result(answerable=False, refused=True, wording="everyday"),
    ]

    metrics = summarize(results)

    assert (metrics["hit_rate"], metrics["mrr"]) == (1.0, 1.0)
    assert metrics["hit_rate_everyday"] == 0.5


async def test_judge_reads_the_rubric_scores() -> None:
    llm = FakeLLM('```json\n{"correctness": 2, "faithfulness": 1, "reason": "Close."}\n```')

    verdict = await judge_answer(PacedLLM(llm, Pacer(0)), "Q?", "Ref.", "[1] src", "A.", Usage())

    assert verdict is not None
    assert (verdict.correctness, verdict.faithfulness, verdict.reason) == (2, 1, "Close.")
    prompt = llm.calls[0][1].content
    assert "Reference answer: Ref." in prompt
    assert "[1] src" in prompt


@pytest.mark.parametrize("reply", ["Looks right to me.", '{"correctness": 5, "faithfulness": 1}'])
async def test_unreadable_judge_reply_gives_no_verdict(reply: str) -> None:
    judge = PacedLLM(FakeLLM(reply), Pacer(0))

    assert await judge_answer(judge, "Q?", "Ref.", "[1] src", "A.", Usage()) is None
