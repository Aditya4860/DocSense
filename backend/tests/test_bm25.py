from pathlib import Path

from app.retrieval.bm25 import BM25Index, load_cached, tokenize


def test_tokenize_lowercases_drops_stopwords_and_keeps_identifiers() -> None:
    assert tokenize("The SP 800-63B rules for MFA, v1.1.") == [
        "sp",
        "800-63b",
        "rules",
        "mfa",
        "v1.1",
    ]


def test_index_round_trips_through_disk(tmp_path: Path) -> None:
    path = tmp_path / "bm25" / "chunks.pkl"
    BM25Index.build(
        [
            ("a", "d1", "password length rules"),
            ("b", "d2", "incident response plan"),
            ("c", "d2", "risk management framework"),
        ]
    ).save(path)

    loaded = BM25Index.load(path)

    assert loaded.chunk_ids == ["a", "b", "c"]
    assert loaded.document_ids == ["d1", "d2", "d2"]
    assert loaded.model is not None
    scores = loaded.model.get_scores(["incident"])
    assert scores[1] > scores[0]


def test_missing_or_empty_index_has_no_model(tmp_path: Path) -> None:
    assert BM25Index.load(tmp_path / "missing.pkl").model is None
    assert BM25Index.build([]).chunk_ids == []


def build_index() -> BM25Index:
    return BM25Index.build(
        [
            ("a", "d1", "Passwords shall be at least 8 characters long."),
            ("b", "d2", "Passwords are compared against a blocklist of breached values."),
            ("c", "d2", "Incident response plans name a coordinator."),
            ("d", "d3", "The risk management framework has four functions."),
        ]
    )


def test_search_ranks_matching_chunks_and_skips_non_matches() -> None:
    hits = build_index().search("breached passwords blocklist", limit=10)

    assert [chunk_id for chunk_id, _ in hits] == ["b", "a"]
    assert hits[0][1] > hits[1][1] > 0


def test_search_respects_limit_and_document_filter() -> None:
    index = build_index()

    assert len(index.search("passwords", limit=1)) == 1
    assert [chunk_id for chunk_id, _ in index.search("passwords", 10, {"d1"})] == ["a"]
    assert index.search("the of and", limit=5) == []


def test_load_cached_rereads_only_after_the_file_changes(tmp_path: Path) -> None:
    path = tmp_path / "index.pkl"
    build_index().save(path)
    first = load_cached(path)

    assert load_cached(path) is first
    BM25Index.build([("z", "d9", "new text")]).save(path)
    assert load_cached(path).chunk_ids == ["z"]
