"""Restated test questions for configs with `restate_model`, cached in data/restatements.jsonl.

The chat restates each question with RESTATE_MODEL before searching (app/retrieval/rewrite.py).
A run fetches only the restatements the file lacks, keyed by model, prompt and question, so it
repeats exactly and a rerun spends no LLM requests. Unlike the chat, a failed call fails the
run: scoring some questions without their restatement would skew it.

    uv run python -m eval.restatements --model openai/gpt-oss-20b [--limit 98]

stores the test set's missing restatements ahead of a run, at most `--limit` requests. Groq's
free tier allows 100 requests a day per model and refills them one every 14.4 minutes; a
rejected request stops the command, keeping what it stored.
"""

import argparse
import asyncio
import hashlib
import sys
from collections.abc import Sequence

from pydantic import BaseModel

from app.config import BACKEND_DIR, get_settings
from app.llm.base import LLMError, Usage, get_llm
from app.llm.prompts import RESTATE_SYSTEM_PROMPT, restate_messages
from app.retrieval.rewrite import clean_restatement
from eval.llm_calls import PacedLLM, Pacer
from eval.testset import load_testset

CACHE_PATH = BACKEND_DIR / "data" / "restatements.jsonl"


class Restatement(BaseModel):
    model: str
    prompt: str  # prompt_version() when it was fetched
    question: str
    restated: str | None


def prompt_version() -> str:
    return hashlib.sha256(RESTATE_SYSTEM_PROMPT.encode("utf-8")).hexdigest()[:12]


def cached(model: str) -> dict[str, str | None]:
    """The stored restatements by question, for `model` and the current prompt."""
    path = CACHE_PATH
    if not path.exists():
        return {}
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = [Restatement.model_validate_json(line) for line in lines]
    key = (model, prompt_version())
    return {row.question: row.restated for row in rows if (row.model, row.prompt) == key}


def append(row: Restatement) -> None:
    with CACHE_PATH.open("a", encoding="utf-8", newline="\n") as file:
        file.write(row.model_dump_json() + "\n")


async def restatements(llm: PacedLLM, questions: Sequence[str]) -> dict[str, str | None]:
    """Each question's restatement by `llm`; the ones not stored yet are fetched and stored."""
    found = cached(llm.model)
    for question in dict.fromkeys(q for q in questions if q not in found):
        restated = clean_restatement(await llm.ask(restate_messages(question), Usage()))
        row = Restatement(
            model=llm.model, prompt=prompt_version(), question=question, restated=restated
        )
        append(row)
        found[question] = restated
    return found


def missing(model: str) -> list[str]:
    """The test set's questions with no stored restatement by `model`, in test set order."""
    found = cached(model)
    return [q for q in dict.fromkeys(q.question for q in load_testset()) if q not in found]


async def fill(model: str, limit: int | None) -> None:
    """Restate up to `limit` of the missing test questions."""
    llm = PacedLLM(get_llm(model), Pacer(get_settings().eval_request_interval))
    await restatements(llm, missing(model)[:limit])


def report(model: str) -> str:
    stored, left = len(cached(model)), len(missing(model))
    return f"{stored} restatements stored, {left} questions still missing"


def main() -> None:
    parser = argparse.ArgumentParser(description="Restate the test questions not stored yet.")
    parser.add_argument("--model", required=True, help="e.g. openai/gpt-oss-20b")
    parser.add_argument("--limit", type=int, help="at most this many LLM requests")
    args = parser.parse_args()
    try:
        asyncio.run(fill(args.model, args.limit))
    except LLMError as exc:
        sys.exit(f"{report(args.model)}; stopped early: {exc}")
    print(report(args.model))


if __name__ == "__main__":
    main()
