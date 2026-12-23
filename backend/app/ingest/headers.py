"""Running headers and footers: the document id, title, date or page number repeated on its pages.

They stay in the indexed text, where they name the document for questions that do (README, "What
failed"), and are left out of the snippets shown with an answer. A block counts as running if it
sits among the first or last EDGE blocks of a page and recurs there, numbers aside, on SHARE of
the document's pages (and on at least MIN_PAGES, so short documents have none).
"""

import re
from collections import Counter
from collections.abc import Iterable

BLOCK_SEPARATOR = "\n\n"  # between the text blocks of a page (app/ingest/parser.py)
EDGE = 3
SHARE = 0.5
MIN_PAGES = 3


def running_key(block: str) -> str:
    """Page numbers and dates change from page to page; the rest of a header does not."""
    return re.sub(r"\d+", "#", block.lower())


def edge_blocks(text: str) -> tuple[list[str], list[str]]:
    blocks = text.split(BLOCK_SEPARATOR)
    return blocks[:EDGE], blocks[-EDGE:]


def page_edges(chunks: Iterable[tuple[int, str]]) -> dict[int, set[str]]:
    """Keys of each page's edge blocks, from its chunks (page, text) in document order: the
    first chunk of a page starts where the page does, its last ends where the page does."""
    edges: dict[int, set[str]] = {}
    last: dict[int, str] = {}
    for page, text in chunks:
        if page not in edges:
            edges[page] = {running_key(block) for block in edge_blocks(text)[0]}
        last[page] = text
    for page, text in last.items():
        edges[page] |= {running_key(block) for block in edge_blocks(text)[1]}
    return edges


def running_blocks(chunks: Iterable[tuple[int, str]]) -> list[str]:
    edges = page_edges(chunks)
    seen = Counter(key for keys in edges.values() for key in keys)
    least = max(MIN_PAGES, SHARE * len(edges))
    return sorted(key for key, count in seen.items() if count >= least)


def without_running_blocks(text: str, running: set[str]) -> str:
    """The chunk without the running blocks at its edges, or as it is if nothing else is left."""
    blocks = text.split(BLOCK_SEPARATOR)
    kept = [
        block
        for i, block in enumerate(blocks)
        if not ((i < EDGE or i >= len(blocks) - EDGE) and running_key(block) in running)
    ]
    return BLOCK_SEPARATOR.join(kept) if kept else text
