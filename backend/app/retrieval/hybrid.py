"""Reciprocal Rank Fusion of several rankings."""

from collections.abc import Sequence

RRF_K = 60


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[str]], k: int = RRF_K
) -> list[tuple[str, float]]:
    """Fuse ranked id lists: score(d) = sum of 1 / (k + rank), ranks counted from 1.

    Ties keep the order in which items were first seen.
    """
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: -item[1])


def normalised_rrf(score: float, lists: int, k: int = RRF_K) -> float:
    """Scale an RRF score to 0-1, where 1 means ranked first in every list."""
    return score / (lists / (k + 1))
