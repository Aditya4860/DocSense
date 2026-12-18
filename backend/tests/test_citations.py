from app.answer.citations import cited_numbers, strip_invalid_citations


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
