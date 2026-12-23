"""Answer pipeline: rewrite -> search -> rerank -> guardrail -> LLM -> citations.

`answer_events` yields (event, data) pairs that the chat endpoint streams as SSE:
`status` (pipeline step), `sources`, `token`, and finally `done`.
"""

import asyncio
import re
import time
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from sqlmodel import Session, col, select

from app.answer.citations import cited_numbers, normalize_citations, strip_invalid_citations
from app.answer.guardrails import sanitize_source_text, should_refuse
from app.config import get_settings
from app.db import get_engine
from app.ingest.headers import without_running_blocks
from app.llm.base import ChatMessage, Usage, cost, get_llm
from app.llm.prompts import NOT_COVERED, PromptSource, answer_messages
from app.models import Document
from app.retrieval.bm25 import tokenize
from app.retrieval.pipeline import default_space, finalise, search
from app.retrieval.rewrite import restated_question, standalone_question
from app.retrieval.synonyms import get_synonyms
from app.retrieval.vector import Candidate

Event = tuple[str, dict[str, Any]]
SNIPPET_CHARS = 320
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


@dataclass(frozen=True)
class Source:
    n: int
    document_id: str
    document_name: str
    page: int
    snippet: str
    score: float


def best_snippet(text: str, query: str, limit: int = SNIPPET_CHARS) -> str:
    """The run of sentences that shares the most words with the query, up to `limit` chars."""
    sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(text) if s.strip()]
    terms = set(tokenize(query))
    best, best_hits = "", -1
    for start in range(len(sentences)):
        window = sentences[start]
        for sentence in sentences[start + 1 :]:
            if len(window) + 1 + len(sentence) > limit:
                break
            window = f"{window} {sentence}"
        hits = len(terms & set(tokenize(window)))
        if hits > best_hits:
            best, best_hits = window, hits
    return best[:limit].rstrip() + ("…" if len(best) > limit else "")


def running_blocks_of(candidates: Sequence[Candidate]) -> dict[str, set[str]]:
    """Each candidate document's running headers and footers, to keep out of its snippets."""
    ids = {c.document_id for c in candidates}
    with Session(get_engine()) as session:
        rows = session.exec(
            select(Document.id, Document.running_blocks).where(col(Document.id).in_(ids))
        ).all()
    return {document_id: set(blocks or []) for document_id, blocks in rows}


def to_sources(
    candidates: Sequence[Candidate], query: str, running: Mapping[str, set[str]]
) -> list[Source]:
    def snippet(c: Candidate) -> str:
        text = without_running_blocks(c.text, running.get(c.document_id, set()))
        return best_snippet(text, query)

    return [
        Source(n, c.document_id, c.document_name, c.page, snippet(c), c.score)
        for n, c in enumerate(candidates, start=1)
    ]


def prompt_sources(candidates: Sequence[Candidate]) -> list[PromptSource]:
    return [
        PromptSource(n, c.document_name, c.page, sanitize_source_text(c.text))
        for n, c in enumerate(candidates, start=1)
    ]


def clean_answer(text: str, source_count: int) -> str:
    """Normalize citation markers, drop ones for sources the model was not given, and trim."""
    valid = set(range(1, source_count + 1))
    return strip_invalid_citations(normalize_citations(text), valid).strip()


def is_not_covered(answer: str) -> bool:
    return answer.strip().rstrip(".").lower() == NOT_COVERED.rstrip(".").lower()


async def restatement(query: str, model: str) -> str | None:
    """The question in the documents' terms for search, or None when RESTATE_MODEL is empty.
    Its tokens stay out of the reply's usage and cost, which are priced for LLM_MODEL."""
    return await restated_question(query, get_llm(model), Usage()) if model else None


async def answer_events(
    question: str, history: Sequence[ChatMessage], document_ids: Sequence[str] | None
) -> AsyncIterator[Event]:
    settings = get_settings()
    started, usage, llm = time.perf_counter(), Usage(), get_llm()
    mode, top_k, synonyms = settings.retrieval_mode, settings.top_k, get_synonyms()

    if history or settings.restate_model:
        yield "status", {"step": "rewriting"}
    query = await standalone_question(question, history, llm, usage)
    restated = await restatement(query, settings.restate_model)
    yield "status", {"step": "searching", "query": query}
    shortlist = await asyncio.to_thread(
        search,
        default_space(),
        query,
        mode,
        top_k,
        document_ids,
        settings.rerank_pool,
        synonyms,
        restated,
    )
    if mode == "hybrid_rerank":
        yield "status", {"step": "reranking"}
    candidates = await asyncio.to_thread(
        finalise, query, mode, shortlist, top_k, synonyms, restated
    )

    refused = should_refuse(mode, [c.score for c in candidates], settings.rerank_min_score)
    running = {} if refused else await asyncio.to_thread(running_blocks_of, candidates)
    sources = [] if refused else to_sources(candidates, query, running)
    yield "sources", {"sources": [asdict(source) for source in sources]}

    if refused:
        answer = NOT_COVERED
        yield "token", {"text": answer}
    else:
        yield "status", {"step": "writing"}
        parts: list[str] = []
        async for text in llm.stream(answer_messages(query, prompt_sources(candidates)), usage):
            parts.append(text)
            yield "token", {"text": text}
        answer = clean_answer("".join(parts), len(sources))

    not_covered = is_not_covered(answer)
    yield (
        "done",
        {
            "answer": answer,
            "cited": [] if not_covered else cited_numbers(answer),
            "not_covered": not_covered,
            "query": query,
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cost": cost(usage, settings),
            "currency": settings.cost_currency,
        },
    )
