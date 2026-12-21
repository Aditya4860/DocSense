"""Per-client-IP rate limit on asking questions (RATE_LIMIT, e.g. "20/minute").

Counts live in process memory, which suits a single-instance demo. Clients are told apart by
`client_address` (see CLIENT_IP_HEADER for running behind a proxy).
"""

from collections.abc import Callable
from typing import ParamSpec, TypeVar, cast

from fastapi import Request, status
from fastapi.responses import JSONResponse
from limits import parse
from slowapi import Limiter

from app.client_ip import client_address
from app.config import get_settings


def client_key(request: Request) -> str:
    return client_address(request.scope) or "unknown"


limiter = Limiter(key_func=client_key)

P = ParamSpec("P")
R = TypeVar("R")


def chat_limit() -> str:
    """Read on every request rather than once at import, so it follows the current settings."""
    return get_settings().rate_limit


def limit_chat(endpoint: Callable[P, R]) -> Callable[P, R]:
    """slowapi's decorator is untyped; this keeps the endpoint's signature for type checking."""
    return cast(Callable[P, R], limiter.limit(chat_limit)(endpoint))


def rate_limit_exceeded(_: Request, __: Exception) -> JSONResponse:
    return JSONResponse(
        {"detail": "Too many questions in a short time. Wait a minute and try again."},
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        headers={"Retry-After": str(parse(chat_limit()).get_expiry())},
    )
