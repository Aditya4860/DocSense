"""Cross-encoder reranking: score (query, passage) pairs jointly, keep the best few."""

import math
from collections.abc import Sequence
from dataclasses import replace
from functools import lru_cache
from typing import Protocol

from fastembed.rerank.cross_encoder import TextCrossEncoder

from app.config import get_settings
from app.ingest.embedder import model_threads
from app.retrieval.vector import Candidate

BATCH_SIZE = 16


def sigmoid(x: float) -> float:
    """Logistic function, written so that large negative logits cannot overflow."""
    if x >= 0:
        return 1 / (1 + math.exp(-x))
    z = math.exp(x)
    return z / (1 + z)


class Reranker(Protocol):
    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        """Relevance of each text to the query, as a probability in [0, 1]."""
        ...


class CrossEncoderReranker:
    """The cross-encoder run with ONNX Runtime (fastembed); its logits become probabilities."""

    def __init__(self, model_name: str) -> None:
        cache_dir = str(get_settings().model_cache_dir)
        self._model = TextCrossEncoder(model_name, cache_dir=cache_dir, threads=model_threads())

    def score(self, query: str, texts: Sequence[str]) -> list[float]:
        if not texts:
            return []
        logits = self._model.rerank(query, list(texts), batch_size=BATCH_SIZE)
        return [sigmoid(logit) for logit in logits]


@lru_cache
def get_reranker(model_name: str = "") -> Reranker:
    return CrossEncoderReranker(model_name or get_settings().reranker_model)


def rerank(
    reranker: Reranker, query: str, candidates: Sequence[Candidate], top_n: int
) -> list[Candidate]:
    scores = reranker.score(query, [candidate.text for candidate in candidates])
    rescored = [replace(c, score=s) for c, s in zip(candidates, scores, strict=True)]
    return sorted(rescored, key=lambda candidate: -candidate.score)[:top_n]
