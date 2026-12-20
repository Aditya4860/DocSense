import pytest

from app.answer.citations import cited_numbers, normalize_citations, strip_invalid_citations
from app.answer.generator import clean_answer


def test_cited_numbers_are_distinct_in_order_of_appearance() -> None:
    assert cited_numbers("A [2]. B [1][2]. C [3]") == [2, 1, 3]


def test_cited_numbers_ignore_non_numeric_brackets() -> None:
    assert cited_numbers("See [a] and [12] and [1,2]") == [12]


def test_strip_invalid_citations_drops_unknown_sources() -> None:
    answer = "Use MFA [1]. Rotate keys [7]. Log events [2][9]."

    assert strip_invalid_citations(answer, {1, 2}) == "Use MFA [1]. Rotate keys. Log events [2]."


def test_strip_invalid_citations_keeps_valid_text_untouched() -> None:
    answer = "Passwords need 8 characters [1], per the guideline [2]."

    assert strip_invalid_citations(answer, {1, 2}) == answer


def test_strip_invalid_citations_with_no_sources_removes_all_markers() -> None:
    assert strip_invalid_citations("Claim [1].", set()) == "Claim."


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Policy is set【4†L13-L16】.", "Policy is set[4]."),
        ("Roles【2】 and oversight【4†source】", "Roles[2] and oversight[4]"),
        ("Already [1] fine", "Already [1] fine"),
    ],
)
def test_native_gpt_oss_markers_become_numbered_citations(raw: str, expected: str) -> None:
    assert normalize_citations(raw) == expected


def test_clean_answer_checks_native_markers_like_numbered_ones() -> None:
    assert (
        clean_answer("Set by policy【1†L2】 and law【9†L1】.", source_count=2)
        == "Set by policy[1] and law."
    )
