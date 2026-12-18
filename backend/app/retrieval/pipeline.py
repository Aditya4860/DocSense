"""Retrieval stages shared by the chat endpoint and the evaluation runner.

`search` returns the shortlist for a mode (vector, or RRF-fused vector + BM25) and
`finalise` cuts it to top_k, reranking first in `hybrid_rerank` mode.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from app.config import RetrievalMode, get_settings
from app.ingest.embedder import get_embedder
from app.retrieval.bm25 import load_cached
from app.retrieval.hybrid import normalised_rrf, reciprocal_rank_fusion
from app.retrieval.reranker import get_reranker, rerank
from app.retrieval.vector import Candidate, fetch_chunks, vector_search

RERANK_POOL = 20


@dataclass(frozen=True)
class SearchSpace:
    """Where an index lives: a Qdrant collection, its BM25 file, and the model that embedded it."""

    collection: str
    bm25_path: Path
    embedding_model: str


def default_space() -> SearchSpace:
    settings = get_settings()
    return SearchSpace(settings.qdrant_collection, settings.bm25_path, settings.embedding_model)


def fuse(
    space: SearchSpace, dense: list[Candidate], sparse_ids: list[str], limit: int
) -> list[Candidate]:
    fused = reciprocal_rank_fusion([[c.chunk_id for c in dense], sparse_ids])[:limit]
    pool = {c.chunk_id: c for c in dense}
    pool |= fetch_chunks(space.collection, [i for i, _ in fused if i not in pool])
    return [replace(pool[i], score=normalised_rrf(score, 2)) for i, score in fused if i in pool]


def search(
    space: SearchSpace,
    query: str,
    mode: RetrievalMode,
    top_k: int,
    document_ids: Sequence[str] | None = None,
) -> list[Candidate]:
    query_vector = get_embedder(space.embedding_model).embed_query(query)
    if mode == "vector":
        return vector_search(space.collection, query_vector, top_k, document_ids)
    dense = vector_search(space.collection, query_vector, RERANK_POOL, document_ids)
    allowed = set(document_ids) if document_ids else None
    sparse = load_cached(space.bm25_path).search(query, RERANK_POOL, allowed)
    limit = RERANK_POOL if mode == "hybrid_rerank" else top_k
    return fuse(space, dense, [chunk_id for chunk_id, _ in sparse], limit)


def finalise(
    query: str, mode: RetrievalMode, shortlist: list[Candidate], top_k: int
) -> list[Candidate]:
    if mode != "hybrid_rerank" or not shortlist:
        return shortlist[:top_k]
    return rerank(get_reranker(), query, shortlist, top_k)


def retrieve(
    space: SearchSpace,
    query: str,
    mode: RetrievalMode,
    top_k: int,
    document_ids: Sequence[str] | None = None,
) -> list[Candidate]:
    return finalise(query, mode, search(space, query, mode, top_k, document_ids), top_k)
