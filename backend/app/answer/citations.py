"""Parse [n] citation markers and drop ones that point at sources the model was not given."""

import re

CITATION_RE = re.compile(r"\[(\d{1,3})\]")
# gpt-oss models fall back to their native marker, e.g. 【4†L13-L16】 or 【2】, for source 4 or 2.
NATIVE_CITATION_RE = re.compile(r"【(\d{1,3})(?:†[^】]*)?】")


def normalize_citations(answer: str) -> str:
    """Rewrite native gpt-oss markers as [n]."""
    return NATIVE_CITATION_RE.sub(r"[\1]", answer)


def cited_numbers(answer: str) -> list[int]:
    """Distinct citation numbers in order of first appearance."""
    return list(dict.fromkeys(int(match) for match in CITATION_RE.findall(answer)))


def strip_invalid_citations(answer: str, valid: set[int]) -> str:
    """Remove markers outside `valid` and tidy the space a removed marker leaves behind."""
    cleaned = CITATION_RE.sub(lambda m: m.group(0) if int(m.group(1)) in valid else "", answer)
    return re.sub(r"[ \t]+([.,;:!?])", r"\1", cleaned)
