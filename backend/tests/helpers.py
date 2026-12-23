"""Test helpers shared across modules: cache reset, fake models and a fixture PDF builder."""

import json
import math
import re
import zlib
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pymupdf

from app.config import get_settings
from app.db import get_engine
from app.ingest.chunker import TokenSpan, get_tokenizer
from app.ingest.embedder import load_embedder
from app.llm.base import ChatMessage, Usage, get_llm
from app.rate_limit import limiter
from app.retrieval.bm25 import tokenize
from app.retrieval.pipeline import query_vector
from app.retrieval.reranker import get_reranker
from app.retrieval.synonyms import get_synonyms
from app.vector_store import close_qdrant
from eval.testset import EvalQuestion

SCANNED_SENTENCE = "The quarterly audit found seven open findings."
TABLE_ROWS = [
    ["Requirement", "Value"],
    ["Minimum length", "8 characters"],
    ["Maximum length", "64 characters"],
]

EVAL_QUESTIONS = [
    EvalQuestion(
        id="q1",
        question="minimum password length requirement",
        answer="At least 8 characters.",
        document="guide.pdf",
        page=2,
    ),
    EvalQuestion(id="u1", question="best pizza toppings in naples", answerable=False),
]


def reset_caches() -> None:
    """Drop cached settings, clients, models and rate-limit counts: each test starts fresh."""
    close_qdrant()
    limiter.reset()
    for cached in (
        get_settings,
        get_engine,
        get_tokenizer,
        load_embedder,
        get_llm,
        get_reranker,
        query_vector,
        get_synonyms,
    ):
        cached.cache_clear()


class PieceTokenizer:
    """Splits words into 3-character pieces; only a word's first piece starts a word."""

    def spans(self, text: str) -> list[TokenSpan]:
        return [
            TokenSpan(i, min(i + 3, word.end()), i == word.start())
            for word in re.finditer(r"\S+", text)
            for i in range(word.start(), word.end(), 3)
        ]


class HashEmbedder:
    """Deterministic bag-of-words vectors, so similar texts get similar embeddings."""

    dimension = 64

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        for token in tokenize(text):
            vector[zlib.crc32(token.encode()) % self.dimension] += 1.0
        norm = math.sqrt(sum(x * x for x in vector)) or 1.0
        return [x / norm for x in vector]

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


def _add_text_page(pdf: pymupdf.Document) -> None:
    page = pdf.new_page()
    body = (
        "Digital identity guidelines describe how verifiers authenticate subscribers. "
        "Passwords must be checked against lists of commonly used or compromised values. "
    ) * 6
    page.insert_textbox(pymupdf.Rect(72, 72, 523, 500), body, fontsize=11)


def _add_table_page(pdf: pymupdf.Document) -> None:
    page = pdf.new_page()
    page.insert_text((72, 80), "Table 1 lists the password length requirements.", fontsize=11)
    for r, row in enumerate(TABLE_ROWS):
        for c, cell in enumerate(row):
            rect = pymupdf.Rect(72 + c * 200, 100 + r * 24, 272 + c * 200, 124 + r * 24)
            page.draw_rect(rect, color=(0, 0, 0), width=0.8)
            page.insert_text((rect.x0 + 4, rect.y0 + 16), cell, fontsize=10)
    page.insert_text((72, 220), "Text after the table explains these values.", fontsize=11)


def _add_scanned_page(pdf: pymupdf.Document) -> None:
    source = pymupdf.open()
    source_page = source.new_page()
    source_page.insert_textbox(
        pymupdf.Rect(60, 80, 540, 400), f"SCANNED NOTICE\n{SCANNED_SENTENCE}", fontsize=22
    )
    pixmap = source_page.get_pixmap(dpi=200)
    page = pdf.new_page()
    page.insert_image(page.rect, pixmap=pixmap)


def build_fixture_pdf(path: Path) -> Path:
    """Three pages: plain text, a ruled table, and an image-only (scanned) page."""
    pdf = pymupdf.open()
    _add_text_page(pdf)
    _add_table_page(pdf)
    _add_scanned_page(pdf)
    pdf.save(path)
    return path


RUNNING_HEADER = "NIST SP 800-63B-4 July 2025"
HEADER_TOPICS = ["passwords", "passkeys", "recovery codes", "session timeouts"]


def build_running_header_pdf(path: Path, pages: int = 4) -> Path:
    """Pages with a running header (id and date), a sentence of their own and a page number."""
    pdf = pymupdf.open()
    for n, topic in enumerate(HEADER_TOPICS[:pages], start=1):
        page = pdf.new_page()
        page.insert_text((72, 40), RUNNING_HEADER, fontsize=9)
        page.insert_text((72, 300), f"This page sets out the rules for {topic}.", fontsize=11)
        page.insert_text((300, 800), str(n), fontsize=9)
    pdf.save(path)
    return path


class FakeLLM:
    """Streams a canned answer word by word and records every prompt it receives."""

    model = "fake-llm"

    def __init__(self, answer: str = "Passwords need at least 8 characters [1].") -> None:
        self.answer = answer
        self.calls: list[list[ChatMessage]] = []

    async def stream(self, messages: Sequence[ChatMessage], usage: Usage) -> AsyncIterator[str]:
        self.calls.append(list(messages))
        for i, word in enumerate(self.answer.split(" ")):
            yield f" {word}" if i else word
        usage.record(120, 30)

    async def ping(self) -> bool:
        return True


class FakeReranker:
    """Scores by the share of query terms found in the text, or a fixed score; records queries."""

    def __init__(self, fixed: float | None = None) -> None:
        self.fixed = fixed
        self.queries: list[str] = []

    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        self.queries.append(query)
        terms = set(tokenize(query))
        return [
            self.fixed if self.fixed is not None else len(terms & set(tokenize(t))) / len(terms)
            for t in texts
        ]


def parse_sse(body: str) -> list[tuple[str, dict[str, Any]]]:
    events = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events
