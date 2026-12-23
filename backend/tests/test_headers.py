from app.ingest.headers import running_blocks, without_running_blocks

HEADER = "NIST SP 800-63B-4 July 2025"


def page(*blocks: str) -> str:
    return "\n\n".join(blocks)


def test_headers_and_page_numbers_found_across_a_pages_chunks() -> None:
    """A page's first chunk starts with its header; its last chunk ends with its number."""
    chunks = [
        (1, page(HEADER, "Passwords need eight characters.")),
        (1, page("They may be longer.", "1")),
        (2, page(HEADER, "Passkeys are synced authenticators.", "2")),
        (3, page(HEADER, "Recovery codes are used once.", "3")),
        (4, page(HEADER, "Sessions time out after an hour.", "4")),
    ]

    assert running_blocks(chunks) == ["#", "nist sp #-#b-# july #"]


def test_a_short_document_has_no_running_blocks() -> None:
    chunks = [(1, page(HEADER, "Passwords.", "1")), (2, page(HEADER, "Passkeys.", "2"))]

    assert running_blocks(chunks) == []


def test_blocks_repeated_mid_page_or_at_the_edge_of_few_pages_are_not_running() -> None:
    openings = ["Cover note", "Overview", "Scope", "Terms"]
    chunks = [
        (n, page(first, f"{w} one.", f"{w} two.", "See Table 1.", f"{w} 3.", f"{w} 4.", f"{w} 5."))
        for n, (first, w) in enumerate(zip(openings, "ABCD", strict=True), start=1)
    ]

    assert running_blocks(chunks) == []


def test_running_blocks_are_dropped_from_a_chunks_edges_only() -> None:
    """Three blocks at each end are edges; the bare "8" in the middle stays."""
    body = ["Passwords need eight characters.", "Or fifteen alone.", "8", "Longer is fine.", "OK."]
    text = page(HEADER, *body, "4")

    assert without_running_blocks(text, {"nist sp #-#b-# july #", "#"}) == page(*body)


def test_a_chunk_of_running_blocks_alone_is_kept_as_it_is() -> None:
    text = page(HEADER, "12")

    assert without_running_blocks(text, {"nist sp #-#b-# july #", "#"}) == text
