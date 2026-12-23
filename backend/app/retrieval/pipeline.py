"""Retrieval stages shared by the chat endpoint and the evaluation runner.

`search` returns the shortlist for a mode (vector, or RRF-fused vector + BM25) and
`finalise` cuts it to top_k, reranking first in `hybrid_rerank` mode. With a synonym list,
keyword search and the reranker get the query plus the documents' terms for its everyday
phrases; the embedding gets the question as asked, which measured better (README). A
restatement of the question in the documents' terms (`restated_question`), when there is one,
is added to the query of every stage.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from app.config import RetrievalMode, get_settings
from app.ingest.embedder import get_embedder
from app.retrieval.bm25 import load_cached
from app.retrieval.hybrid import normalised_rrf, reciprocal_rank_fusion
from app.retrieval.reranker import get_reranker, rerank
from app.retrieval.synonyms import Synonyms
from app.retrieval.vector import Candidate, fetch_chunks, vector_search

CANDIDATES = 20  # taken from each retriever (dense, BM25) before fusion
RERANK_POOL = 20  # fused candidates the cross-encoder scores (RERANK_POOL setting)
QUERY_CACHE_SIZE = 1024


@dataclass(frozen=True)
class SearchSpace:
    """Where an index lives: a Qdrant collection, its BM25 file, and the model that embedded it."""

    collection: str
    bm25_path: Path
    embedding_model: str


def default_space() -> SearchSpace:
    settings = get_settings()
    return SearchSpace(settings.qdrant_collection, settings.bm25_path, settings.embedding_model)


@lru_cache(maxsize=QUERY_CACHE_SIZE)
def query_vector(model_name: str, query: str) -> tuple[float, ...]:
    """Repeated questions (the suggested ones, retries) skip the embedding model."""
    return tuple(get_embedder(model_name).embed_query(query))


def warm_up() -> None:
    """Load the models at startup, so the first question doesn't wait ~25 s for them."""
    get_embedder().embed_query("warm up")
    if get_settings().retrieval_mode == "hybrid_rerank":
        get_reranker().score("warm up", ["warm up"])


def with_restatement(query: str, restated: str | None) -> str:
    return query if restated is None else f"{query} {restated}"


def keyword_query(query: str, synonyms: Synonyms | None) -> str:
    return synonyms.expand(query) if synonyms else query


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
    rerank_pool: int = RERANK_POOL,
    synonyms: Synonyms | None = None,
    restated: str | None = None,
) -> list[Candidate]:
    text = with_restatement(query, restated)
    vector = list(query_vector(space.embedding_model, text))
    if mode == "vector":
        return vector_search(space.collection, vector, top_k, document_ids)
    dense = vector_search(space.collection, vector, CANDIDATES, document_ids)
    allowed = None if document_ids is None else set(document_ids)
    keywords = keyword_query(text, synonyms)
    sparse = load_cached(space.bm25_path).search(keywords, CANDIDATES, allowed)
    limit = rerank_pool if mode == "hybrid_rerank" else top_k
    return fuse(space, dense, [chunk_id for chunk_id, _ in sparse], limit)


def finalise(
    query: str,
    mode: RetrievalMode,
    shortlist: list[Candidate],
    top_k: int,
    synonyms: Synonyms | None = None,
    restated: str | None = None,
) -> list[Candidate]:
    if mode != "hybrid_rerank" or not shortlist:
        return shortlist[:top_k]
    text = keyword_query(with_restatement(query, restated), synonyms)
    return rerank(get_reranker(), text, shortlist, top_k)


def retrieve(
    space: SearchSpace,
    query: str,
    mode: RetrievalMode,
    top_k: int,
    document_ids: Sequence[str] | None = None,
    rerank_pool: int = RERANK_POOL,
    synonyms: Synonyms | None = None,
    restated: str | None = None,
) -> list[Candidate]:
    shortlist = search(space, query, mode, top_k, document_ids, rerank_pool, synonyms, restated)
    return finalise(query, mode, shortlist, top_k, synonyms, restated)
