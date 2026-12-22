"""Dense retrieval from Qdrant, optionally restricted to a set of documents."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from qdrant_client.models import FieldCondition, Filter, MatchAny, Record, ScoredPoint

from app.vector_store import get_qdrant


@dataclass(frozen=True)
class Candidate:
    """A retrieved chunk. `score` is the relevance score of the stage that produced it."""

    chunk_id: str
    document_id: str
    document_name: str
    page: int
    text: str
    score: float


def documents_filter(document_ids: Sequence[str] | None) -> Filter | None:
    if document_ids is None:
        return None
    return Filter(must=[FieldCondition(key="document_id", match=MatchAny(any=list(document_ids)))])


def to_candidate(point: ScoredPoint | Record, score: float) -> Candidate:
    payload: dict[str, Any] = point.payload or {}
    return Candidate(
        chunk_id=str(point.id),
        document_id=str(payload["document_id"]),
        document_name=str(payload["document_name"]),
        page=int(payload["page"]),
        text=str(payload["text"]),
        score=score,
    )


def vector_search(
    collection: str, query_vector: list[float], limit: int, document_ids: Sequence[str] | None
) -> list[Candidate]:
    """`document_ids` limits the search; None searches every document, [] none."""
    client = get_qdrant()
    if (document_ids is not None and not document_ids) or not client.collection_exists(collection):
        return []
    points = client.query_points(
        collection,
        query=query_vector,
        limit=limit,
        query_filter=documents_filter(document_ids),
        with_payload=True,
    ).points
    return [to_candidate(point, point.score) for point in points]


def fetch_chunks(collection: str, chunk_ids: Sequence[str]) -> dict[str, Candidate]:
    """Look up chunks by id (for keyword hits), scored 0 until fused."""
    if not chunk_ids:
        return {}
    records = get_qdrant().retrieve(collection, list(chunk_ids), with_payload=True)
    return {str(record.id): to_candidate(record, 0.0) for record in records}
