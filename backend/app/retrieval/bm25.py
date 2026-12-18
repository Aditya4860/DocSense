"""Keyword index over all chunks (rank-bm25), pickled to disk per collection."""

import math
import pickle
import re
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from rank_bm25 import BM25Okapi

TOKEN_RE = re.compile(r"[a-z0-9]+(?:[.-][a-z0-9]+)*")
STOPWORDS = frozenset(
    "a an and are as at be but by for from has have if in into is it its of on or such that the "
    "their then there these they this to was were what when where which while who will with".split()
)


class LuceneBM25(BM25Okapi):  # type: ignore[misc]
    """BM25 with Lucene's IDF, log(1 + (N - n + 0.5) / (n + 0.5)), which is never negative.

    The Okapi IDF in rank-bm25 gives zero weight to any term found in half the chunks or more.
    """

    def _calc_idf(self, nd: dict[str, int]) -> None:
        for word, freq in nd.items():
            self.idf[word] = math.log(1 + (self.corpus_size - freq + 0.5) / (freq + 0.5))


_loaded: dict[Path, tuple[int, "BM25Index"]] = {}


def tokenize(text: str) -> list[str]:
    return [token for token in TOKEN_RE.findall(text.lower()) if token not in STOPWORDS]


@dataclass
class BM25Index:
    chunk_ids: list[str]
    document_ids: list[str]
    model: LuceneBM25 | None

    @classmethod
    def build(cls, chunks: list[tuple[str, str, str]]) -> "BM25Index":
        """Build from (chunk_id, document_id, text) triples."""
        if not chunks:
            return cls([], [], None)
        chunk_ids, document_ids, texts = zip(*chunks, strict=True)
        model = LuceneBM25([tokenize(text) for text in texts])
        return cls(list(chunk_ids), list(document_ids), model)

    def search(
        self, query: str, limit: int, document_ids: Collection[str] | None = None
    ) -> list[tuple[str, float]]:
        """Best-scoring (chunk_id, score) pairs with a positive score."""
        terms = tokenize(query)
        if self.model is None or not terms:
            return []
        scores = self.model.get_scores(terms)
        hits: list[tuple[str, float]] = []
        for i in sorted(range(len(scores)), key=lambda i: -scores[i]):
            if scores[i] <= 0 or len(hits) == limit:
                break
            if document_ids is None or self.document_ids[i] in document_ids:
                hits.append((self.chunk_ids[i], float(scores[i])))
        return hits

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(pickle.dumps(self))
        tmp.replace(path)
        # Coarse filesystem timestamps can hide back-to-back saves, so refresh the cache here.
        _loaded[path] = (path.stat().st_mtime_ns, self)

    @classmethod
    def load(cls, path: Path) -> "BM25Index":
        if not path.exists():
            return cls([], [], None)
        index = pickle.loads(path.read_bytes())
        if not isinstance(index, cls):
            raise TypeError(f"{path} does not contain a BM25 index")
        return index


def load_cached(path: Path) -> BM25Index:
    """The index at `path`, re-read when another process has changed the file."""
    mtime = path.stat().st_mtime_ns if path.exists() else -1
    cached = _loaded.get(path)
    if cached is None or cached[0] != mtime:
        cached = (mtime, BM25Index.load(path))
        _loaded[path] = cached
    return cached[1]
