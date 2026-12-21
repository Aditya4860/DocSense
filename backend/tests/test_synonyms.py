from pathlib import Path

import pytest

from app.config import BACKEND_DIR, get_settings
from app.retrieval.synonyms import Synonyms, get_synonyms, load_synonyms, parse_synonyms
from tests.helpers import reset_caches

LIST = Synonyms(
    {
        "single-factor": ["on its own", "password alone"],
        "authentication": ["log in", "sign in"],
        "phishing-resistant": ["can't be phished"],
    }
)


def test_an_everyday_phrase_adds_the_documents_term() -> None:
    assert LIST.expand("Can a password on its own be enough?") == (
        "Can a password on its own be enough? single-factor"
    )


def test_phrases_match_any_case_hyphen_and_plural() -> None:
    assert LIST.terms_for("How do I Log-In?") == ["authentication"]
    assert LIST.terms_for("Are sign ins logged?") == ["authentication"]
    assert LIST.terms_for("Which logins expire?") == []


def test_phrases_match_whole_words_only() -> None:
    assert LIST.terms_for("What is a blog intro?") == []
    assert LIST.terms_for("catalog in stock") == []


def test_curly_apostrophes_match_straight_ones() -> None:
    assert LIST.terms_for("Which keys can\u2019t be phished?") == ["phishing-resistant"]


def test_a_term_already_in_the_query_is_not_added_again() -> None:
    query = "Is single factor authentication on its own enough to log in?"

    assert LIST.expand(query) == query


def test_a_query_without_phrases_is_unchanged() -> None:
    assert LIST.expand("What is AAL2?") == "What is AAL2?"


def test_parse_rejects_a_term_without_a_phrase_list() -> None:
    with pytest.raises(ValueError, match="'mfa' needs a list"):
        parse_synonyms("mfa: two-factor\n", "test.yaml")
    with pytest.raises(ValueError, match="expected 'term"):
        parse_synonyms("- just a list\n", "test.yaml")


def test_shipped_list_loads_and_expands() -> None:
    synonyms = load_synonyms(BACKEND_DIR / "data" / "synonyms.yaml")

    assert "single-factor" in synonyms.terms_for("Is a password by itself enough?")


def test_setting_points_at_the_list_and_empty_turns_it_off(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert get_synonyms() is None  # conftest empties SYNONYMS_FILE

    (tmp_path / "mine.yaml").write_text("gai: [chatbot]\n", encoding="utf-8")
    monkeypatch.setenv("SYNONYMS_FILE", str(tmp_path / "mine.yaml"))
    reset_caches()
    synonyms = get_synonyms()

    assert synonyms is not None
    assert synonyms.terms_for("a chatbot") == ["gai"]


def test_the_list_is_on_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SYNONYMS_FILE")
    reset_caches()

    assert get_settings().synonyms_file == BACKEND_DIR / "data" / "synonyms.yaml"
