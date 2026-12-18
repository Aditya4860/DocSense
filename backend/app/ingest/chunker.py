"""Token-based chunking that never crosses page boundaries and never starts mid-word."""

from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

from tokenizers import Tokenizer as HFTokenizer

from app.config import get_settings
from app.ingest.parser import ParsedPage


@dataclass(frozen=True)
class TokenSpan:
    start: int
    end: int
    word_start: bool


class Tokenizer(Protocol):
    def spans(self, text: str) -> list[TokenSpan]: ...


@dataclass(frozen=True)
class TextChunk:
    document_id: str
    page: int
    chunk_index: int
    text: str
    token_count: int


class ModelTokenizer:
    """The embedding model's own tokenizer, so chunk sizes match what the model sees."""

    def __init__(self, model_name: str) -> None:
        self._tokenizer = HFTokenizer.from_pretrained(model_name)
        self._tokenizer.no_truncation()
        self._tokenizer.no_padding()

    def spans(self, text: str) -> list[TokenSpan]:
        encoding = self._tokenizer.encode(text, add_special_tokens=False)
        word_ids = encoding.word_ids
        return [
            TokenSpan(start, end, i == 0 or word_ids[i] != word_ids[i - 1])
            for i, (start, end) in enumerate(encoding.offsets)
        ]


@lru_cache
def get_tokenizer(model_name: str = "") -> Tokenizer:
    return ModelTokenizer(model_name or get_settings().embedding_model)


def _snap_to_word_start(spans: list[TokenSpan], index: int, floor: int) -> int:
    """Move `index` back to the nearest word start above `floor`; keep it if there is none."""
    for i in range(index, floor - 1, -1):
        if spans[i].word_start:
            return i
    return index


def token_windows(spans: list[TokenSpan], size: int, overlap: int) -> list[tuple[int, int]]:
    """Half-open [start, end) token windows of at most `size` with about `overlap` shared."""
    if overlap >= size:
        raise ValueError("chunk overlap must be smaller than chunk size")
    windows: list[tuple[int, int]] = []
    start, total = 0, len(spans)
    while start < total:
        end = min(start + size, total)
        if end < total:
            end = _snap_to_word_start(spans, end, start + 1)
        windows.append((start, end))
        if end == total:
            break
        start = _snap_to_word_start(spans, max(end - overlap, start + 1), start + 1)
    return windows


def split_text(text: str, tokenizer: Tokenizer, size: int, overlap: int) -> list[tuple[str, int]]:
    spans = tokenizer.spans(text)
    return [
        (text[spans[start].start : spans[end - 1].end], end - start)
        for start, end in token_windows(spans, size, overlap)
    ]


def chunk_pages(
    document_id: str,
    pages: Iterable[ParsedPage],
    tokenizer: Tokenizer,
    size: int,
    overlap: int,
) -> list[TextChunk]:
    chunks: list[TextChunk] = []
    for page in pages:
        for text, token_count in split_text(page.text, tokenizer, size, overlap):
            chunks.append(TextChunk(document_id, page.number, len(chunks), text, token_count))
    return chunks
