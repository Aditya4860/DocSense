"""Per-client-IP rate limits: asking questions (RATE_LIMIT, e.g. "20/minute") and, in demo
mode, uploading (UPLOAD_RATE_LIMIT).

Counts live in process memory, which suits a single-instance demo. Clients are told apart by
`client_address` (see CLIENT_IP_HEADER for running behind a proxy).
"""

from collections.abc import Callable
from typing import ParamSpec, TypeVar, cast

from fastapi import Request, status
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded

from app.client_ip import client_address
from app.config import get_settings


def client_key(request: Request) -> str:
    return client_address(request.scope) or "unknown"


limiter = Limiter(key_func=client_key)

P = ParamSpec("P")
R = TypeVar("R")


# Read on every request rather than once at import, so the limits follow the current settings.
def chat_limit() -> str:
    return get_settings().rate_limit


def upload_limit() -> str:
    return get_settings().upload_rate_limit


def outside_demo() -> bool:
    return not get_settings().demo_mode


# slowapi's decorator is untyped; these keep each endpoint's signature for type checking.
def limit_chat(endpoint: Callable[P, R]) -> Callable[P, R]:
    message = "Too many questions in a short time. Wait a minute and try again."
    return cast(Callable[P, R], limiter.limit(chat_limit, error_message=message)(endpoint))


def limit_uploads(endpoint: Callable[P, R]) -> Callable[P, R]:
    message = "Too many uploads from this address for now. Try again later."
    decorator = limiter.limit(upload_limit, error_message=message, exempt_when=outside_demo)
    return cast(Callable[P, R], decorator(endpoint))


def rate_limit_exceeded(_: Request, exc: Exception) -> JSONResponse:
    exceeded = cast(RateLimitExceeded, exc)
    window = exceeded.limit.limit.get_expiry() if exceeded.limit else 60
    return JSONResponse(
        {"detail": exceeded.detail},
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        headers={"Retry-After": str(window)},
    )
