import asyncio
import json
import random
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlmodel import Session, select

from app.db import get_engine
from app.llm.base import ChatMessage, LLMError, Usage
from app.models import EvalResult, EvalRun
from eval import gate, llm_calls, testset
from eval.config import config_names, config_path, load_config
from eval.gate import Baseline, gate_passes
from eval.llm_calls import PacedLLM, Pacer, parse_json_reply
from eval.testset import (
    EvalQuestion,
    draft_answerable,
    interleave,
    load_testset,
    read_drafts,
    spread,
    write_drafts,
)
from tests.helpers import FakeLLM


class FlakyLLM(FakeLLM):
    """Fails the first `failures` calls, then answers."""

    def __init__(self, failures: int) -> None:
        super().__init__("ok")
        self.failures = failures

    async def stream(self, messages: Sequence[ChatMessage], usage: Usage) -> AsyncIterator[str]:
        if self.failures:
            self.failures -= 1
            raise LLMError("busy")
        async for text in super().stream(messages, usage):
            yield text


class QueueLLM(FakeLLM):
    """Replies with the next canned text on each call."""

    def __init__(self, replies: list[str]) -> None:
        super().__init__()
        self.replies = replies

    async def stream(self, messages: Sequence[ChatMessage], usage: Usage) -> AsyncIterator[str]:
        self.calls.append(list(messages))
        yield self.replies.pop(0)


def test_parse_json_reply_finds_the_object_in_fenced_text() -> None:
    assert parse_json_reply('Sure:\n```json\n{"a": [1, 2]}\n```') == {"a": [1, 2]}
    with pytest.raises(ValueError, match="no JSON"):
        parse_json_reply("no braces here")


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Freeze the pacer's clock and record the delays it asks for (timers are coarse on CI)."""
    requested: list[float] = []

    async def record(seconds: float) -> None:
        requested.append(seconds)

    monkeypatch.setattr(llm_calls, "time", SimpleNamespace(monotonic=lambda: 100.0))
    monkeypatch.setattr(llm_calls, "asyncio", SimpleNamespace(sleep=record))
    return requested


async def test_pacer_spaces_calls_apart(sleeps: list[float]) -> None:
    pacer = Pacer(0.05)
    await pacer.wait()
    await pacer.wait()

    assert sleeps == [pytest.approx(0.05)]


async def test_pacer_queues_concurrent_callers(sleeps: list[float]) -> None:
    pacer = Pacer(0.05)

    await asyncio.gather(*(pacer.wait() for _ in range(3)))

    assert sleeps == [pytest.approx(0.05), pytest.approx(0.1)]


async def test_paced_llm_retries_transient_failures() -> None:
    llm = PacedLLM(FlakyLLM(failures=2), Pacer(0), retries=2, backoff=0)

    assert await llm.ask([ChatMessage("user", "hi")], Usage()) == "ok"


async def test_paced_llm_gives_up_after_its_retries() -> None:
    llm = PacedLLM(FlakyLLM(failures=3), Pacer(0), retries=2, backoff=0)

    with pytest.raises(LLMError):
        await llm.ask([ChatMessage("user", "hi")], Usage())


def test_shipped_configs_load() -> None:
    names = config_names()

    assert {"vector", "hybrid", "hybrid_rerank"} <= set(names)
    for name in names:
        config = load_config(name)
        assert config.name == name
        assert config.chunk_overlap < config.chunk_size


def test_config_can_be_named_by_path_relative_to_eval() -> None:
    assert config_path("configs/hybrid.yaml") == config_path("hybrid")
    with pytest.raises(FileNotFoundError):
        config_path("nope")


def write_jsonl(path: Path, rows: list[dict[str, object]]) -> Path:
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def test_load_testset_validates_questions(tmp_path: Path) -> None:
    good = {"id": "q1", "question": "Q?", "answer": "A.", "document": "a.pdf", "page": 2}
    unanswerable = {"id": "u1", "question": "Pizza?", "answerable": False}

    questions = load_testset(write_jsonl(tmp_path / "ok.jsonl", [good, unanswerable]))

    assert [q.answerable for q in questions] == [True, False]
    with pytest.raises(ValueError, match="needs answer"):
        load_testset(write_jsonl(tmp_path / "bad.jsonl", [good | {"page": None}]))
    with pytest.raises(ValueError, match="duplicate"):
        load_testset(write_jsonl(tmp_path / "dup.jsonl", [good, good]))


def test_an_everyday_rewording_must_expect_its_originals_page(tmp_path: Path) -> None:
    good = {"id": "q1", "question": "Q?", "answer": "A.", "document": "a.pdf", "page": 2}
    reworded = good | {"id": "e1", "question": "Plain Q?", "wording": "everyday", "rewords": "q1"}

    questions = load_testset(write_jsonl(tmp_path / "ok.jsonl", [good, reworded]))

    assert [(q.wording, q.rewords) for q in questions] == [("document", None), ("everyday", "q1")]
    with pytest.raises(ValueError, match="same page as q1"):
        load_testset(write_jsonl(tmp_path / "page.jsonl", [good, reworded | {"page": 3}]))
    with pytest.raises(ValueError, match="same page as q9"):
        load_testset(write_jsonl(tmp_path / "gone.jsonl", [good, reworded | {"rewords": "q9"}]))
    with pytest.raises(ValueError, match="only an everyday-wording question rewords"):
        EvalQuestion.model_validate(reworded | {"wording": "document"})


def test_an_everyday_question_need_not_reword_another() -> None:
    fresh = {"id": "d1", "question": "Plain Q?", "answer": "A.", "document": "a.pdf", "page": 7}

    question = EvalQuestion.model_validate(fresh | {"wording": "everyday"})

    assert (question.wording, question.rewords) == ("everyday", None)


def test_spread_picks_evenly_spaced_questions() -> None:
    questions = [EvalQuestion(id=str(i), question="?", answerable=False) for i in range(10)]

    assert [q.id for q in spread(questions, 3)] == ["0", "3", "6"]
    assert len(spread(questions, None)) == 10


def test_interleave_alternates_documents_and_skips_repeated_pages() -> None:
    rows = [("a.pdf", 1, "x"), ("a.pdf", 1, "y"), ("a.pdf", 2, "z"), ("b.pdf", 5, "w")]

    picked = list(interleave(rows, random.Random(0)))

    assert {(d, p) for d, p, _ in picked} == {("a.pdf", 1), ("a.pdf", 2), ("b.pdf", 5)}
    assert len(picked) == 3
    assert picked[0][0] != picked[1][0]


async def test_draft_skips_passages_without_content() -> None:
    replies = ['{"skip": true}', '{"question": "How long?", "answer": "Eight."}', "not json"]
    llm = QueueLLM([*replies, '{"question": "Who?", "answer": "Them."}'])
    rows = [("a.pdf", 1, "toc"), ("b.pdf", 2, "facts"), ("a.pdf", 3, "x"), ("b.pdf", 4, "y")]

    paced = PacedLLM(llm, Pacer(0))

    drafts = [d async for d in draft_answerable(paced, rows, 2, random.Random(1))]

    assert [d["question"] for d in drafts] == ["How long?", "Who?"]
    assert all(d["answerable"] and d["document"] and d["page"] for d in drafts)


async def test_drafting_resumes_where_the_file_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [("a.pdf", 1, "one"), ("a.pdf", 2, "two"), ("b.pdf", 3, "three")]
    monkeypatch.setattr(testset, "sample_chunks", lambda: rows)
    llm = QueueLLM(['{"question": "Next?", "answer": "Yes."}', '{"questions": ["Pizza?"]}'])
    monkeypatch.setattr(testset, "get_llm", lambda model="": llm)
    out = write_jsonl(
        tmp_path / "drafts.jsonl",
        [
            {
                "id": "q001",
                "question": "Q?",
                "answer": "A.",
                "document": "a.pdf",
                "page": 1,
                "answerable": True,
            }
        ],
    )

    await write_drafts(out, count=2, unanswerable=1, seed=0, model="m")

    drafts = read_drafts(out)
    assert [d["id"] for d in drafts] == ["q001", "q002", "u001"]
    assert (drafts[1]["document"], drafts[1]["page"]) != ("a.pdf", 1)
    assert drafts[2] == {"id": "u001", "question": "Pizza?", "answerable": False}


async def test_everyday_drafts_skip_pages_the_testset_uses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [("a.pdf", 1, "used"), ("a.pdf", 2, "free"), ("b.pdf", 3, "free too")]
    monkeypatch.setattr(testset, "sample_chunks", lambda: rows)
    monkeypatch.setattr(
        testset,
        "TESTSET_PATH",
        write_jsonl(
            tmp_path / "set.jsonl",
            [{"id": "q1", "question": "Q?", "answer": "A.", "document": "a.pdf", "page": 1}],
        ),
    )
    llm = QueueLLM(['{"question": "Plain?", "answer": "Yes."}'] * 2)
    monkeypatch.setattr(testset, "get_llm", lambda model="": llm)
    out = tmp_path / "drafts.jsonl"

    await write_drafts(out, count=5, unanswerable=3, seed=0, model="m", everyday=True)

    drafts = read_drafts(out)
    assert [d["id"] for d in drafts] == ["d001", "d002"]
    assert {(d["document"], d["page"]) for d in drafts} == {("a.pdf", 2), ("b.pdf", 3)}
    assert all(d["wording"] == "everyday" for d in drafts)
    assert "plain words" in llm.calls[0][0].content


def test_gate_allows_a_drop_up_to_the_tolerance() -> None:
    baseline = Baseline(config="hybrid", questions=30, hit_rate=0.9, tolerance=0.03)

    assert gate_passes(baseline, {"hit_rate": 0.9, "hit_rate_everyday": None})
    assert gate_passes(baseline, {"hit_rate": 0.87})
    assert not gate_passes(baseline, {"hit_rate": 0.8666})


def test_gate_checks_the_everyday_hit_rate_once_it_has_a_baseline() -> None:
    baseline = Baseline(config="hybrid", questions=30, hit_rate=0.9, hit_rate_everyday=0.7)

    assert gate_passes(baseline, {"hit_rate": 0.9, "hit_rate_everyday": 0.67})
    assert not gate_passes(baseline, {"hit_rate": 0.9, "hit_rate_everyday": 0.66})
    assert not gate_passes(baseline, {"hit_rate": 0.9, "hit_rate_everyday": None})


@pytest.mark.usefixtures("samples")
def test_gate_measures_without_leaving_a_run_behind() -> None:
    measured = gate.measure(Baseline(config="hybrid_rerank", questions=2, hit_rate=1.0))

    assert measured == {"hit_rate": 1.0, "hit_rate_everyday": None}
    with Session(get_engine()) as session:
        assert session.exec(select(EvalRun)).all() == []
        assert session.exec(select(EvalResult)).all() == []


def test_gate_exits_with_an_error_on_regression(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "baseline.json"
    path.write_text('{"config": "hybrid", "questions": 30, "hit_rate": 0.9}', encoding="utf-8")
    monkeypatch.setattr(gate, "BASELINE_PATH", path)
    monkeypatch.setattr(gate, "measure", lambda baseline: {"hit_rate": 0.8})
    monkeypatch.setattr("sys.argv", ["gate"])

    with pytest.raises(SystemExit, match="regressed"):
        gate.main()


def test_gate_update_records_the_new_baseline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "baseline.json"
    path.write_text('{"config": "hybrid", "questions": 30, "hit_rate": 0.9}', encoding="utf-8")
    monkeypatch.setattr(gate, "BASELINE_PATH", path)
    measured = {"hit_rate": 0.83331, "hit_rate_everyday": 0.71428}
    monkeypatch.setattr(gate, "measure", lambda baseline: measured)
    monkeypatch.setattr("sys.argv", ["gate", "--update"])

    gate.main()

    saved = Baseline.model_validate_json(path.read_text(encoding="utf-8"))
    assert (saved.hit_rate, saved.hit_rate_everyday) == (0.8333, 0.7143)
