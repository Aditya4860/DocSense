"""Evaluation metrics: retrieval (hit rate @k, MRR), refusals, latency, cost, and an LLM judge."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from pydantic import BaseModel, Field, ValidationError

from app.llm.base import ChatMessage, Usage
from app.models import EvalResult
from eval.llm_calls import PacedLLM, parse_json_reply

JUDGE_SYSTEM_PROMPT = """You grade answers from a document question-answering system. \
Be strict and consistent.

You get a question, a reference answer written from the source document, the numbered \
sources the system retrieved, and the system's answer. Score two things.

correctness: does the system's answer state the facts in the reference answer?
  2 = all key facts of the reference are present and nothing contradicts it
  1 = partly right: a key fact is missing or imprecise, but nothing contradicts the reference
  0 = wrong, contradicts the reference, or does not answer the question

faithfulness: is every claim in the system's answer supported by the retrieved sources? \
Judge against the sources only, not the reference or your own knowledge.
  2 = every claim is supported by the sources
  1 = mostly supported; one minor detail is not in the sources
  0 = a material claim is missing from, or contradicts, the sources

Reply with JSON only: {"correctness": 0|1|2, "faithfulness": 0|1|2, "reason": "<one sentence>"}"""


@dataclass(frozen=True)
class PageRef:
    document: str
    page: int


class Verdict(BaseModel):
    correctness: int = Field(ge=0, le=2)
    faithfulness: int = Field(ge=0, le=2)
    reason: str = ""


def first_hit_rank(retrieved: Sequence[PageRef], expected: PageRef) -> int | None:
    """1-based rank of the first retrieved chunk from the expected page, if any."""
    return next((rank for rank, ref in enumerate(retrieved, start=1) if ref == expected), None)


def hit_at_k(retrieved: Sequence[PageRef], expected: PageRef, k: int) -> bool:
    rank = first_hit_rank(retrieved, expected)
    return rank is not None and rank <= k


def reciprocal_rank(retrieved: Sequence[PageRef], expected: PageRef) -> float:
    rank = first_hit_rank(retrieved, expected)
    return 0.0 if rank is None else 1.0 / rank


def mean(values: Iterable[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    return sum(present) / len(present) if present else None


def percentile(values: Sequence[float], p: float) -> float | None:
    """Linear interpolation between closest ranks, as numpy's default."""
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * p / 100
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def refusal_correct(result: EvalResult) -> bool | None:
    """Declined exactly when the documents don't cover the question (None: no decision made)."""
    return None if result.refused is None else result.refused != result.answerable


def passed(result: EvalResult) -> bool | None:
    """Unanswerable: correctly declined. Answerable: page retrieved, answered, judged correct."""
    if not result.answerable:
        return refusal_correct(result)
    if result.refused or not result.hit:
        return False
    return result.correctness is None or result.correctness >= 0.5


def as_number(flag: bool | None) -> float | None:
    return None if flag is None else float(flag)


def summarize(results: Sequence[EvalResult]) -> dict[str, float | None]:
    """Hit rate and MRR are over questions in the documents' own wording, as in every earlier
    run, so they stay comparable; the everyday rewordings get a hit rate of their own."""
    answerable = [result for result in results if result.answerable]
    document = [result for result in answerable if result.wording == "document"]
    everyday = [result for result in answerable if result.wording == "everyday"]
    latencies = [float(result.latency_ms) for result in results]
    return {
        "hit_rate": mean(as_number(result.hit) for result in document),
        "hit_rate_everyday": mean(as_number(result.hit) for result in everyday),
        "mrr": mean(result.reciprocal_rank for result in document),
        "refusal_accuracy": mean(as_number(refusal_correct(result)) for result in results),
        "faithfulness": mean(result.faithfulness for result in results),
        "correctness": mean(result.correctness for result in answerable),
        "latency_p50_ms": percentile(latencies, 50),
        "latency_p95_ms": percentile(latencies, 95),
        "cost_per_question": mean(result.cost for result in results),
    }


def judge_messages(question: str, reference: str, sources: str, answer: str) -> list[ChatMessage]:
    user = (
        f"Question: {question}\n\nReference answer: {reference}\n\n"
        f"Retrieved sources:\n\n{sources}\n\nSystem's answer: {answer}"
    )
    return [ChatMessage("system", JUDGE_SYSTEM_PROMPT), ChatMessage("user", user)]


async def judge_answer(
    judge: PacedLLM, question: str, reference: str, sources: str, answer: str, usage: Usage
) -> Verdict | None:
    """Grade one answer with the fixed rubric; None if the judge's reply can't be read."""
    reply = await judge.ask(judge_messages(question, reference, sources, answer), usage)
    try:
        return Verdict.model_validate(parse_json_reply(reply))
    except (ValueError, ValidationError):
        return None
