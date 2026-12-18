"""Cross-encoder reranking: score (query, passage) pairs jointly, keep the best few."""

from collections.abc import Sequence
from dataclasses import replace
from functools import lru_cache
from typing import Protocol

from app.config import get_settings
from app.retrieval.vector import Candidate


class Reranker(Protocol):
    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        """Relevance of each text to the query, as a probability in [0, 1]."""
        ...


class CrossEncoderReranker:
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import CrossEncoder

        self._model = CrossEncoder(model_name, device="cpu", max_length=512)

    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        if not texts:
            return []
        scores = self._model.predict(
            [(query, text) for text in texts], batch_size=16, show_progress_bar=False
        )
        return [float(score) for score in scores]


@lru_cache
def get_reranker(model_name: str = "") -> Reranker:
    return CrossEncoderReranker(model_name or get_settings().reranker_model)


def rerank(
    reranker: Reranker, query: str, candidates: Sequence[Candidate], top_n: int
) -> list[Candidate]:
    scores = reranker.score(query, [candidate.text for candidate in candidates])
    rescored = [replace(c, score=s) for c, s in zip(candidates, scores, strict=True)]
    return sorted(rescored, key=lambda candidate: -candidate.score)[:top_n]
