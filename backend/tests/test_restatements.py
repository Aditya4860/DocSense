import sys
from collections.abc import AsyncIterator, Sequence

import pytest

from app.llm.base import ChatMessage, LLMError, Usage
from app.llm.prompts import RESTATE_SYSTEM_PROMPT
from eval import restatements
from eval.llm_calls import PacedLLM, Pacer
from eval.restatements import Restatement, append, cached, prompt_version
from tests.helpers import EVAL_QUESTIONS, FakeLLM


class DownLLM(FakeLLM):
    def stream(self, messages: Sequence[ChatMessage], usage: Usage) -> AsyncIterator[str]:
        raise LLMError("rate limited")


def paced(llm: FakeLLM) -> PacedLLM:
    return PacedLLM(llm, Pacer(0), retries=0)


def stored(question: str, restated: str, model: str = "fake-llm", prompt: str = "") -> None:
    version = prompt or prompt_version()
    append(Restatement(model=model, prompt=version, question=question, restated=restated))


async def test_only_questions_not_stored_yet_are_restated_and_stored() -> None:
    stored("How short can it be?", "What is the minimum password length?")
    llm = FakeLLM("What is the\nmaximum session \u2011 length?")

    found = await restatements.restatements(
        paced(llm), ["How short can it be?", "How long can I stay in?", "How long can I stay in?"]
    )

    assert found == {
        "How short can it be?": "What is the minimum password length?",
        "How long can I stay in?": "What is the maximum session - length?",
    }
    assert [call[0].content for call in llm.calls] == [RESTATE_SYSTEM_PROMPT]
    assert cached("fake-llm") == found
    again = FakeLLM()
    await restatements.restatements(paced(again), list(found))
    assert again.calls == []


@pytest.mark.parametrize(("model", "prompt"), [("other-model", ""), ("fake-llm", "an-old-prompt")])
async def test_another_model_or_prompt_restates_again(model: str, prompt: str) -> None:
    stored("How short can it be?", "Stale restatement.", model=model, prompt=prompt)
    llm = FakeLLM("Fresh restatement.")

    found = await restatements.restatements(paced(llm), ["How short can it be?"])

    assert found == {"How short can it be?": "Fresh restatement."}


async def test_a_failed_restatement_fails_the_run_instead_of_skipping_it() -> None:
    with pytest.raises(LLMError):
        await restatements.restatements(paced(DownLLM()), ["How short can it be?"])

    assert cached("fake-llm") == {}


async def test_filling_restates_the_missing_test_questions_up_to_the_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    questions = [EVAL_QUESTIONS[0], EVAL_QUESTIONS[1], EVAL_QUESTIONS[0]]
    monkeypatch.setattr(restatements, "load_testset", lambda: questions)
    llm = FakeLLM("Restated.")
    monkeypatch.setattr(restatements, "get_llm", lambda model="": llm)
    stored("best pizza toppings in naples", "Already restated.")

    assert restatements.missing("fake-llm") == [EVAL_QUESTIONS[0].question]
    await restatements.fill("fake-llm", 0)
    assert llm.calls == []
    await restatements.fill("fake-llm", None)
    assert len(llm.calls) == 1
    assert restatements.missing("fake-llm") == []


def test_a_rejected_request_stops_the_command_with_what_is_stored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(restatements, "load_testset", lambda: EVAL_QUESTIONS[:2])
    monkeypatch.setattr(restatements, "get_llm", lambda model="": DownLLM())
    monkeypatch.setattr(restatements, "PacedLLM", lambda client, pacer: paced(client))
    monkeypatch.setattr(sys, "argv", ["restatements", "--model", "fake-llm"])
    stored(EVAL_QUESTIONS[0].question, "Already restated.")

    with pytest.raises(SystemExit) as stop:
        restatements.main()

    assert stop.value.code == (
        "1 restatements stored, 1 questions still missing; stopped early: rate limited"
    )
