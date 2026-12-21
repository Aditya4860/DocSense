"""Request IDs and structured JSON logs.

Every HTTP request gets an id (the caller's `X-Request-ID` when it is well-formed, else a new
one). The id is echoed in the response header, attached to every log line written while the
request runs (background ingestion included), and one access line is logged when it finishes.
"""

import json
import logging
import re
import time
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from loguru import logger as loguru_logger
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.client_ip import client_address

REQUEST_ID_HEADER = "X-Request-ID"
VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")

if TYPE_CHECKING:
    from loguru import Message as LoguruMessage

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
access_logger = logging.getLogger("app.access")

TEXT_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

# Attributes every LogRecord has; anything else came in through `extra=` and is logged as a field.
# uvicorn's color_message repeats the message with ANSI codes.
RECORD_ATTRS = frozenset(vars(logging.makeLogRecord({}))) | {"message", "asctime", "color_message"}
# Model libraries attach their own stderr handlers when imported, which would print their
# warnings a second time, unformatted.
LIBRARY_LOGGERS = ("huggingface_hub",)
# fastembed logs through loguru; its records are forwarded to this stdlib logger.
FASTEMBED_LOGGER = "fastembed"


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        entry |= {key: value for key, value in vars(record).items() if key not in RECORD_ATTRS}
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def configure_logging(level: str, json_lines: bool) -> None:
    """Send every log line, uvicorn's included, to stderr; the access line is ours."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter() if json_lines else logging.Formatter(TEXT_FORMAT))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers.clear()
        logging.getLogger(name).propagate = True
    logging.getLogger("uvicorn.access").disabled = True


def forward_loguru(message: "LoguruMessage") -> None:
    record = message.record
    logging.getLogger(FASTEMBED_LOGGER).log(record["level"].no, record["message"])


def adopt_library_loggers() -> None:
    """Call once the model libraries are imported: their records then reach only our handler."""
    for name in LIBRARY_LOGGERS:
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    loguru_logger.remove()
    loguru_logger.add(forward_loguru, level="WARNING", format="{message}")


def incoming_request_id(scope: Scope) -> str | None:
    value = Headers(scope=scope).get(REQUEST_ID_HEADER)
    return value if value and VALID_REQUEST_ID.fullmatch(value) else None


class RequestContextMiddleware:
    """Pure ASGI, so a streamed response is timed to its last byte, not its first.

    The access line is written when the body ends: background tasks (ingestion) run after
    that, still under the request's id, but do not count towards its duration.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = incoming_request_id(scope) or uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code, logged = 500, False

        async def send_with_id(message: Message) -> None:
            nonlocal status_code, logged
            if message["type"] == "http.response.start":
                status_code = message["status"]
                MutableHeaders(scope=message).append(REQUEST_ID_HEADER, request_id)
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                log_request(scope, status_code, time.perf_counter() - started)
                logged = True

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            if not logged:
                log_request(scope, status_code, time.perf_counter() - started)
            request_id_var.reset(token)


def log_request(scope: Scope, status_code: int, seconds: float) -> None:
    access_logger.info(
        "%s %s %s",
        scope["method"],
        scope["path"],
        status_code,
        extra={
            "method": scope["method"],
            "path": scope["path"],
            "status": status_code,
            "duration_ms": round(seconds * 1000, 1),
            "client_ip": client_address(scope),
        },
    )
