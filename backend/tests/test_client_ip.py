import pytest
from pydantic import ValidationError
from starlette.types import Scope

from app.client_ip import client_address
from app.config import get_settings

FORGED = (b"x-forwarded-for", b"203.0.113.7")
PROXY = ("10.0.0.5", 4000)


def scope(*headers: tuple[bytes, bytes], client: tuple[str, int] | None = PROXY) -> Scope:
    return {"type": "http", "headers": list(headers), "client": client}


def use_header(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setenv("CLIENT_IP_HEADER", name)
    get_settings.cache_clear()


def test_without_a_header_setting_the_connection_address_is_used() -> None:
    assert client_address(scope((b"cf-connecting-ip", b"198.51.100.1"), FORGED)) == "10.0.0.5"


def test_the_configured_header_wins_whatever_its_case(monkeypatch: pytest.MonkeyPatch) -> None:
    use_header(monkeypatch, "CF-Connecting-IP")

    assert client_address(scope(FORGED, (b"cf-connecting-ip", b" 198.51.100.1 "))) == "198.51.100.1"


@pytest.mark.parametrize("headers", [(), ((b"cf-connecting-ip", b"  "),)])
def test_a_missing_or_blank_header_falls_back_to_the_connection(
    monkeypatch: pytest.MonkeyPatch, headers: tuple[tuple[bytes, bytes], ...]
) -> None:
    use_header(monkeypatch, "CF-Connecting-IP")

    assert client_address(scope(*headers)) == "10.0.0.5"
    assert client_address(scope(*headers, client=None)) is None


@pytest.mark.parametrize("value", ["CF-Connecting-IP: 1.2.3.4", "cf connecting ip"])
def test_a_malformed_header_name_is_rejected(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    use_header(monkeypatch, value)

    with pytest.raises(ValidationError, match="not a header name"):
        get_settings()
