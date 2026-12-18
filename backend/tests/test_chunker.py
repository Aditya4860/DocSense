import itertools

import pytest

from app.ingest.chunker import TokenSpan, chunk_pages, token_windows
from app.ingest.parser import ParsedPage
from tests.helpers import PieceTokenizer

WORDS = " ".join(f"word{i:03d}" for i in range(200))
PAGES = [ParsedPage(1, WORDS), ParsedPage(2, ""), ParsedPage(3, "Short closing page text.")]


def windows(text: str, size: int, overlap: int) -> list[tuple[int, int]]:
    return token_windows(PieceTokenizer().spans(text), size, overlap)


def test_chunks_respect_the_token_limit() -> None:
    chunks = chunk_pages("doc", PAGES, PieceTokenizer(), size=40, overlap=8)

    assert chunks
    assert all(chunk.token_count <= 40 for chunk in chunks)
    assert all(len(PieceTokenizer().spans(chunk.text)) == chunk.token_count for chunk in chunks)


def test_chunks_never_cross_page_boundaries() -> None:
    chunks = chunk_pages("doc", PAGES, PieceTokenizer(), size=40, overlap=8)
    page_text = {page.number: page.text for page in PAGES}

    assert {chunk.page for chunk in chunks} == {1, 3}
    assert all(chunk.text in page_text[chunk.page] for chunk in chunks)
    assert chunks[-1].text == "Short closing page text."


def test_chunks_start_and_end_on_word_boundaries() -> None:
    chunks = chunk_pages("doc", PAGES[:1], PieceTokenizer(), size=40, overlap=8)

    assert all(chunk.text.split()[0] in WORDS.split() for chunk in chunks)
    assert all(chunk.text.split()[-1] in WORDS.split() for chunk in chunks)


def test_chunks_carry_document_page_and_sequential_index() -> None:
    chunks = chunk_pages("doc-1", PAGES, PieceTokenizer(), size=40, overlap=8)

    assert all(chunk.document_id == "doc-1" for chunk in chunks)
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))


def test_consecutive_windows_overlap_by_at_least_the_configured_tokens() -> None:
    result = windows(WORDS, size=40, overlap=8)

    for (_, end), (next_start, _) in itertools.pairwise(result):
        assert 8 <= end - next_start <= 8 + 2  # snapping back to a word start adds < 3 pieces


def test_zero_overlap_windows_tile_the_text() -> None:
    result = windows(WORDS, size=40, overlap=0)

    assert result[0][0] == 0
    assert all(end == next_start for (_, end), (next_start, _) in itertools.pairwise(result))
    assert result[-1][1] == len(PieceTokenizer().spans(WORDS))


def test_word_longer_than_the_window_still_progresses() -> None:
    spans = [TokenSpan(i, i + 1, i == 0) for i in range(25)]

    assert token_windows(spans, size=10, overlap=2) == [(0, 10), (8, 18), (16, 25)]


def test_overlap_must_be_smaller_than_size() -> None:
    with pytest.raises(ValueError, match="overlap"):
        token_windows([], size=8, overlap=8)
