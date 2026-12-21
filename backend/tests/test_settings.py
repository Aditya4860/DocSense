import pytest
from pydantic import ValidationError

from app.config import get_settings


@pytest.fixture
def origins(monkeypatch: pytest.MonkeyPatch) -> "pytest.MonkeyPatch":
    get_settings.cache_clear()
    return monkeypatch


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://docsense.vercel.app", ["https://docsense.vercel.app"]),
        ("https://docsense.vercel.app/", ["https://docsense.vercel.app"]),
        (
            "https://docsense.vercel.app, http://localhost:3000",
            ["https://docsense.vercel.app", "http://localhost:3000"],
        ),
        ('["http://localhost:3000"]', ["http://localhost:3000"]),
        ('"https://docsense.vercel.app"', ["https://docsense.vercel.app"]),
        ("https://a.app,,", ["https://a.app"]),
    ],
)
def test_cors_origins_accept_plain_comma_separated_and_json(
    origins: pytest.MonkeyPatch, value: str, expected: list[str]
) -> None:
    origins.setenv("CORS_ORIGINS", value)

    assert get_settings().cors_origins == expected


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("docsense.vercel.app", "is not an address like"),
        ('["http://localhost:3000"', "not a valid JSON list"),
    ],
)
def test_cors_origins_explain_what_is_wrong(
    origins: pytest.MonkeyPatch, value: str, message: str
) -> None:
    origins.setenv("CORS_ORIGINS", value)

    with pytest.raises(ValidationError, match=message):
        get_settings()
