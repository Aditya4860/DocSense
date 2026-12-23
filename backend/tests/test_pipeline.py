from collections.abc import Collection
from pathlib import Path

import pytest
from sqlmodel import Session

from app.config import RetrievalMode, get_settings
from app.db import get_engine, init_db
from app.ingest import embedder
from app.ingest.indexer import ingest_document
from app.models import Document
from app.retrieval import pipeline
from app.retrieval.bm25 import BM25Index
from app.retrieval.pipeline import (
    default_space,
    finalise,
    query_vector,
    retrieve,
    search,
    warm_up,
)
from app.retrieval.synonyms import Synonyms
from tests.helpers import FakeReranker, HashEmbedder, build_fixture_pdf

pytestmark = pytest.mark.usefixtures("fake_models")
QUERY = "minimum password length requirement"


@pytest.fixture
def indexed(fake_models: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Two ingested copies of the fixture PDF (fake models); returns their document ids."""
    monkeypatch.setattr(pipeline, "get_reranker", FakeReranker)
    init_db()
    ids = []
    for name in ("first.pdf", "second.pdf"):
        path = build_fixture_pdf(tmp_path / name)
        with Session(get_engine()) as session:
            document = Document(name=name, file_path=str(path), size_bytes=path.stat().st_size)
            session.add(document)
            session.commit()
            ids.append(document.id)
        ingest_document(ids[-1])
    return ids


@pytest.mark.usefixtures("indexed")
@pytest.mark.parametrize("mode", ["vector", "hybrid", "hybrid_rerank"])
def test_every_mode_ranks_the_matching_page_first(mode: RetrievalMode) -> None:
    results = retrieve(default_space(), QUERY, mode, 3)

    assert 0 < len(results) <= 3
    assert results[0].page == 2
    assert {r.document_name for r in results} <= {"first.pdf", "second.pdf"}


@pytest.mark.usefixtures("indexed")
def test_rerank_shortlist_is_wider_than_top_k() -> None:
    assert len(search(default_space(), QUERY, "hybrid_rerank", 1)) > 1


@pytest.mark.usefixtures("indexed")
def test_hybrid_scores_are_sorted_and_normalised() -> None:
    scores = [r.score for r in retrieve(default_space(), QUERY, "hybrid", 4)]

    assert scores == sorted(scores, reverse=True)
    assert all(0 < s <= 1 for s in scores)


def test_document_filter_limits_results(indexed: list[str]) -> None:
    results = retrieve(default_space(), QUERY, "hybrid_rerank", 5, [indexed[1]])

    assert results
    assert {r.document_id for r in results} == {indexed[1]}


@pytest.mark.usefixtures("indexed")
@pytest.mark.parametrize("mode", ["vector", "hybrid", "hybrid_rerank"])
@pytest.mark.parametrize("none", [[], ()])
def test_an_empty_document_list_searches_nothing(mode: RetrievalMode, none: list[str]) -> None:
    """Not every document: in demo mode an empty list can mean "nothing this visitor may see"."""
    assert retrieve(default_space(), QUERY, mode, 5, none) == []


def test_empty_index_returns_nothing() -> None:
    assert retrieve(default_space(), QUERY, "hybrid_rerank", 5) == []


@pytest.mark.usefixtures("indexed")
def test_the_rerank_pool_caps_the_shortlist() -> None:
    assert len(search(default_space(), QUERY, "hybrid_rerank", 1, rerank_pool=2)) == 2


class CountingEmbedder(HashEmbedder):
    def __init__(self) -> None:
        super().__init__()
        self.queries: list[str] = []

    def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return super().embed_query(text)


@pytest.fixture
def counting(monkeypatch: pytest.MonkeyPatch) -> tuple[CountingEmbedder, FakeReranker]:
    models = CountingEmbedder(), FakeReranker()
    monkeypatch.setattr(pipeline, "get_embedder", lambda model_name="": models[0])
    monkeypatch.setattr(pipeline, "get_reranker", lambda model_name="": models[1])
    return models


def test_a_repeated_question_is_embedded_once(
    counting: tuple[CountingEmbedder, FakeReranker],
) -> None:
    first = query_vector("model", QUERY)
    second = query_vector("model", QUERY)

    assert first == second
    assert counting[0].queries == [QUERY]


@pytest.mark.parametrize(("mode", "reranks"), [("hybrid_rerank", 1), ("hybrid", 0)])
def test_warm_up_loads_the_models_the_mode_needs(
    counting: tuple[CountingEmbedder, FakeReranker],
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    reranks: int,
) -> None:
    monkeypatch.setenv("RETRIEVAL_MODE", mode)
    get_settings.cache_clear()

    warm_up()

    assert len(counting[0].queries) == 1
    assert len(counting[1].queries) == reranks


@pytest.fixture
def keyword_queries(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The queries BM25 is searched with, in order."""
    queries: list[str] = []
    original = BM25Index.search

    def spy(
        self: BM25Index, query: str, limit: int, document_ids: Collection[str] | None = None
    ) -> list[tuple[str, float]]:
        queries.append(query)
        return original(self, query, limit, document_ids)

    monkeypatch.setattr(BM25Index, "search", spy)
    return queries


@pytest.mark.usefixtures("indexed")
def test_synonyms_reach_keyword_search_and_the_reranker_but_not_the_embedding(
    counting: tuple[CountingEmbedder, FakeReranker], keyword_queries: list[str]
) -> None:
    synonyms = Synonyms({"minimum length": ["how short"], "password": ["passphrase"]})
    question = "How short can a passphrase be?"
    expanded = f"{question} minimum length password"

    results = retrieve(default_space(), question, "hybrid_rerank", 3, synonyms=synonyms)

    assert results[0].page == 2  # the length table
    assert counting[0].queries == [question]
    assert keyword_queries == [expanded]
    assert counting[1].queries == [expanded]


@pytest.mark.usefixtures("indexed")
def test_a_restatement_joins_the_question_at_every_stage(
    counting: tuple[CountingEmbedder, FakeReranker], keyword_queries: list[str]
) -> None:
    question = "How short can a secret be?"
    restated = "What is the minimum password length requirement?"
    both = f"{question} {restated}"

    shortlist = search(default_space(), question, "hybrid_rerank", 3, restated=restated)
    results = finalise(question, "hybrid_rerank", shortlist, 3, restated=restated)

    assert results[0].page == 2  # the length table
    assert counting[0].queries == [both]
    assert keyword_queries == [both]
    assert counting[1].queries == [both]


def test_the_default_embedder_and_its_name_share_one_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(embedder, "FastEmbedEmbedder", lambda name: object())

    assert embedder.get_embedder() is embedder.get_embedder(get_settings().embedding_model)
