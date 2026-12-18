import pytest

from app.retrieval.hybrid import RRF_K, normalised_rrf, reciprocal_rank_fusion


def test_rrf_sums_reciprocal_ranks_with_k_60() -> None:
    fused = dict(reciprocal_rank_fusion([["a", "b", "c"], ["c", "a"]]))

    assert RRF_K == 60
    assert fused["a"] == pytest.approx(1 / 61 + 1 / 62)
    assert fused["b"] == pytest.approx(1 / 62)
    assert fused["c"] == pytest.approx(1 / 63 + 1 / 61)


def test_rrf_orders_by_fused_score() -> None:
    # c: 1/63 + 1/61 = 0.032266 just beats b: 2/62 = 0.032258; a: 1/61; d: 1/63.
    ranking = [item for item, _ in reciprocal_rank_fusion([["a", "b", "c"], ["c", "b", "d"]])]

    assert ranking == ["c", "b", "a", "d"]


def test_rrf_items_in_both_lists_beat_items_in_one() -> None:
    ranking = [item for item, _ in reciprocal_rank_fusion([["x", "shared"], ["y", "shared"]])]

    assert ranking[0] == "shared"


def test_rrf_ties_keep_first_seen_order() -> None:
    ranking = [item for item, _ in reciprocal_rank_fusion([["a"], ["b"]])]

    assert ranking == ["a", "b"]


def test_rrf_handles_empty_rankings() -> None:
    assert reciprocal_rank_fusion([[], []]) == []


def test_normalised_rrf_is_one_for_first_place_everywhere() -> None:
    assert normalised_rrf(2 / (RRF_K + 1), lists=2) == pytest.approx(1.0)
    assert normalised_rrf(1 / (RRF_K + 1), lists=2) == pytest.approx(0.5)
