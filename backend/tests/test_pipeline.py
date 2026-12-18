from pathlib import Path

import pytest
from sqlmodel import Session

from app.config import RetrievalMode
from app.db import get_engine, init_db
from app.ingest.indexer import ingest_document
from app.models import Document
from app.retrieval import pipeline
from app.retrieval.pipeline import default_space, retrieve, search
from tests.helpers import FakeReranker, build_fixture_pdf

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


def test_empty_index_returns_nothing() -> None:
    assert retrieve(default_space(), QUERY, "hybrid_rerank", 5) == []
