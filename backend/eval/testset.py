"""The test set, and a script that drafts new questions with the LLM for human review.

Each line of `data/testset.jsonl` is one question: the page that answers it, or
`answerable: false` for questions the documents don't cover. Draft candidates with
    uv run python -m eval.testset --count 100 --unanswerable 20
then read `data/testset_draft.jsonl`, fix or drop questions, and copy the good ones over.
Drafts are saved as they arrive; rerun the same command to continue after a quota error.
"""

import argparse
import asyncio
import json
import random
from collections import defaultdict
from collections.abc import AsyncIterator, Collection, Iterator, Sequence
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, model_validator
from sqlmodel import Session, col, select

from app.config import BACKEND_DIR, get_settings
from app.db import get_engine
from app.llm.base import ChatMessage, Usage, get_llm
from app.models import Chunk, Document, DocumentStatus
from eval.llm_calls import PacedLLM, Pacer, parse_json_reply

TESTSET_PATH = BACKEND_DIR / "data" / "testset.jsonl"
DRAFT_PATH = BACKEND_DIR / "data" / "testset_draft.jsonl"
MIN_CHUNK_TOKENS = 120
CONTEXT_CHARS = 700

Row = tuple[str, int, str]  # document name, page, chunk text

DRAFT_SYSTEM_PROMPT = """You write evaluation questions for a document question-answering system.

You get the list of documents in the collection and one passage from one of them. Write one \
question that this passage answers on its own, and a short reference answer taken from it.

Rules:
- Ask about a specific fact, requirement, number, definition or recommendation in the passage.
- Phrase it the way a practitioner would ask, in your own words; don't copy long phrases.
- Name the document only if the question would otherwise be ambiguous in this collection.
- The reference answer is one or two sentences and uses only facts from the passage.
- If the passage has no substantive content (table of contents, references, index, front \
matter, a bare figure caption), reply {"skip": true}.

Reply with JSON only: {"question": "...", "answer": "..."} or {"skip": true}"""

UNANSWERABLE_SYSTEM_PROMPT = """You write evaluation questions that a document collection does \
NOT answer.

You get the names of the documents and a few passages from them. Write the requested number \
of questions a user of this collection might plausibly ask but that these documents don't \
answer: other standards or laws, vendors and products, dates and people, or details the \
documents never give. Make about one in four everyday questions unrelated to the collection.

Reply with JSON only: {"questions": ["...", "..."]}"""


class EvalQuestion(BaseModel):
    id: str
    question: str
    answer: str | None = None
    document: str | None = None
    page: int | None = None
    answerable: bool = True
    # "document": phrased in the documents' own terms; "everyday": the question `rewords`
    # asked in plain words, as someone who hasn't read the documents would ask it.
    wording: Literal["document", "everyday"] = "document"
    rewords: str | None = None

    @model_validator(mode="after")
    def _answerable_has_source(self) -> Self:
        if self.answerable and not (self.answer and self.document and self.page):
            raise ValueError(f"{self.id}: an answerable question needs answer, document, page")
        if (self.wording == "everyday") != (self.rewords is not None):
            raise ValueError(f"{self.id}: an everyday-wording question names the one it rewords")
        return self


def load_testset(path: Path = TESTSET_PATH) -> list[EvalQuestion]:
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    questions = [EvalQuestion.model_validate_json(line) for line in lines]
    ids = [question.id for question in questions]
    if len(set(ids)) != len(ids):
        raise ValueError(f"{path.name} has duplicate question ids")
    check_rewordings(questions)
    return questions


def check_rewordings(questions: Sequence[EvalQuestion]) -> None:
    """A rewording asks the same thing, so it must expect the same page as its original."""
    by_id = {question.id: question for question in questions}
    for question in questions:
        if question.rewords is None:
            continue
        original = by_id.get(question.rewords)
        expected = (question.answerable, question.document, question.page)
        if original is None or (original.answerable, original.document, original.page) != expected:
            raise ValueError(f"{question.id} must expect the same page as {question.rewords}")


def spread(questions: Sequence[EvalQuestion], count: int | None) -> list[EvalQuestion]:
    """`count` questions evenly spaced through the set (all of them when count is None)."""
    if count is None or count >= len(questions):
        return list(questions)
    return [questions[i * len(questions) // count] for i in range(count)]


def interleave(rows: Sequence[Row], rng: random.Random) -> Iterator[Row]:
    """Rows shuffled, alternating between documents, at most one per page."""
    by_document: dict[str, list[Row]] = defaultdict(list)
    for row in rows:
        by_document[row[0]].append(row)
    queues = list(by_document.values())
    for queue in queues:
        rng.shuffle(queue)
    seen: set[tuple[str, int]] = set()
    while any(queues):
        for queue in queues:
            if queue:
                document, page, text = queue.pop()
                if (document, page) not in seen:
                    seen.add((document, page))
                    yield document, page, text


def sample_chunks() -> list[Row]:
    """Every substantial chunk of the ready sample documents."""
    query = (
        select(Document.name, Chunk.page, Chunk.text)
        .join(Document, col(Chunk.document_id) == col(Document.id))
        .where(col(Document.is_sample), Document.status == DocumentStatus.READY)
        .where(col(Chunk.token_count) >= MIN_CHUNK_TOKENS)
    )
    with Session(get_engine()) as session:
        return [(name, page, text) for name, page, text in session.exec(query).all()]


def draft_messages(documents: Sequence[str], passage: str) -> list[ChatMessage]:
    user = f"Documents: {', '.join(documents)}\n\nPassage:\n{passage}"
    return [ChatMessage("system", DRAFT_SYSTEM_PROMPT), ChatMessage("user", user)]


def unanswerable_messages(
    documents: Sequence[str], passages: Sequence[str], count: int
) -> list[ChatMessage]:
    excerpts = "\n\n".join(passage[:CONTEXT_CHARS] for passage in passages)
    user = f"Documents: {', '.join(documents)}\n\nPassages:\n{excerpts}\n\nWrite {count} questions."
    return [ChatMessage("system", UNANSWERABLE_SYSTEM_PROMPT), ChatMessage("user", user)]


async def draft_answerable(
    llm: PacedLLM,
    rows: Sequence[Row],
    count: int,
    rng: random.Random,
    done_pages: Collection[tuple[str, int]] = (),
) -> AsyncIterator[dict[str, Any]]:
    """Yield up to `count` drafts from pages not in `done_pages`, one LLM call per passage."""
    documents = sorted({row[0] for row in rows})
    produced = 0
    for document, page, text in interleave(rows, rng):
        if produced == count:
            return
        if (document, page) in done_pages:
            continue
        try:
            reply = parse_json_reply(await llm.ask(draft_messages(documents, text), Usage()))
        except ValueError:
            continue
        if reply.get("skip") or not reply.get("question") or not reply.get("answer"):
            continue
        produced += 1
        yield {
            "question": str(reply["question"]).strip(),
            "answer": str(reply["answer"]).strip(),
            "document": document,
            "page": page,
            "answerable": True,
            "context": text[:CONTEXT_CHARS],
        }


async def draft_unanswerable(
    llm: PacedLLM, rows: Sequence[Row], count: int, rng: random.Random
) -> list[dict[str, Any]]:
    documents = sorted({row[0] for row in rows})
    passages = [text for _, _, text in rng.sample(list(rows), min(6, len(rows)))]
    reply = parse_json_reply(
        await llm.ask(unanswerable_messages(documents, passages, count), Usage())
    )
    questions = [str(question).strip() for question in reply.get("questions", [])][:count]
    return [{"question": question, "answerable": False} for question in questions]


def read_drafts(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


async def write_drafts(out: Path, count: int, unanswerable: int, seed: int, model: str) -> None:
    """Append drafts to `out` as they arrive, continuing from any drafts already there."""
    rows = sample_chunks()
    if not rows:
        raise SystemExit("No sample chunks found: run `python -m app.ingest.load_samples` first.")
    existing = read_drafts(out)
    answerable = [d for d in existing if d["answerable"]]
    done_pages = {(d["document"], d["page"]) for d in answerable}
    rng = random.Random(seed)
    llm = PacedLLM(get_llm(model), Pacer(get_settings().eval_request_interval))
    with out.open("a", encoding="utf-8") as sink:
        n = len(answerable)
        async for item in draft_answerable(llm, rows, count - n, rng, done_pages):
            n += 1
            sink.write(json.dumps({"id": f"q{n:03d}"} | item) + "\n")
            sink.flush()
            print(f"{n}/{count} {item['document']} p.{item['page']}: {item['question']}")
        if len(existing) == len(answerable):
            drafted = await draft_unanswerable(llm, rows, unanswerable, rng)
            for i, item in enumerate(drafted, start=1):
                sink.write(json.dumps({"id": f"u{i:03d}"} | item) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Draft test questions for human review.")
    parser.add_argument("--count", type=int, default=100, help="answerable questions")
    parser.add_argument("--unanswerable", type=int, default=20)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--model", default="", help="default: JUDGE_MODEL, else LLM_MODEL")
    parser.add_argument("--out", type=Path, default=DRAFT_PATH, help="appended to if it exists")
    args = parser.parse_args()
    model = args.model or get_settings().judge_model
    asyncio.run(write_drafts(args.out, args.count, args.unanswerable, args.seed, model))
    print(f"Drafts are in {args.out}. Review them, then copy the good ones to testset.jsonl.")


if __name__ == "__main__":
    main()
