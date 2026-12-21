"""Query expansion: everyday phrases in a question add the documents' own term to the search.

The list (SYNONYMS_FILE, YAML) maps each document term to the phrases people use for it.
A phrase matches whole words in any case, a space or hyphen between its words, with or
without a final "s".
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from app.config import get_settings

STRAIGHT_APOSTROPHES = str.maketrans({"\u2018": "'", "\u2019": "'"})


def phrase_pattern(phrase: str) -> re.Pattern[str]:
    words = [re.escape(word) for word in re.split(r"[\s-]+", phrase.strip().lower()) if word]
    if not words:
        raise ValueError("a synonym phrase needs at least one word")
    return re.compile(r"(?<!\w)" + r"[\s-]+".join(words) + r"s?(?!\w)", re.IGNORECASE)


@dataclass(frozen=True)
class Synonym:
    term: str
    term_pattern: re.Pattern[str]
    phrase_patterns: tuple[re.Pattern[str], ...]

    def adds_to(self, query: str) -> bool:
        """The query uses an everyday phrase for this term, but not the term itself."""
        if self.term_pattern.search(query):
            return False
        return any(pattern.search(query) for pattern in self.phrase_patterns)


class Synonyms:
    def __init__(self, mapping: dict[str, list[str]]) -> None:
        self.entries = [
            Synonym(term, phrase_pattern(term), tuple(phrase_pattern(p) for p in phrases))
            for term, phrases in mapping.items()
        ]

    def terms_for(self, query: str) -> list[str]:
        text = query.translate(STRAIGHT_APOSTROPHES)
        return [entry.term for entry in self.entries if entry.adds_to(text)]

    def expand(self, query: str) -> str:
        """The query with the document terms for its everyday phrases appended."""
        return " ".join([query, *self.terms_for(query)])


def parse_synonyms(text: str, source: str) -> Synonyms:
    data = yaml.safe_load(text) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{source}: expected 'term: [phrase, ...]' lines")
    mapping: dict[str, list[str]] = {}
    for term, phrases in data.items():
        if not isinstance(phrases, list) or not all(isinstance(p, str) for p in phrases):
            raise ValueError(f"{source}: {term!r} needs a list of phrases")
        mapping[str(term)] = phrases
    return Synonyms(mapping)


def load_synonyms(path: Path) -> Synonyms:
    return parse_synonyms(path.read_text(encoding="utf-8"), str(path))


@lru_cache
def get_synonyms() -> Synonyms | None:
    """The configured list, or None when SYNONYMS_FILE is empty (expansion off)."""
    path = get_settings().synonyms_file
    return load_synonyms(path) if path else None
