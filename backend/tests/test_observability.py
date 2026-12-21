import json
import logging
import sys

import pytest
from fastapi.testclient import TestClient
from loguru import logger as loguru_logger

from app.config import get_settings
from app.observability import JsonFormatter, adopt_library_loggers, request_id_var


def make_record(**extra: object) -> logging.LogRecord:
    record = logging.makeLogRecord({"name": "app.test", "levelname": "INFO", "msg": "hello %s"})
    record.args = ("world",)
    record.__dict__.update(extra)
    return record


def test_json_lines_carry_extra_fields_and_the_request_id() -> None:
    token = request_id_var.set("abc123")
    try:
        line = json.loads(JsonFormatter().format(make_record(status=200, path="/health")))
    finally:
        request_id_var.reset(token)
    assert line["message"] == "hello world"
    assert line["logger"] == "app.test"
    assert line["request_id"] == "abc123"
    assert (line["status"], line["path"]) == (200, "/health")
    assert line["time"].endswith("+00:00")


def test_json_lines_include_the_traceback() -> None:
    try:
        raise ValueError("boom")
    except ValueError:
        record = make_record()
        record.exc_info = sys.exc_info()
    line = json.loads(JsonFormatter().format(record))
    assert "ValueError: boom" in line["exception"]
    assert line["request_id"] is None


def test_each_response_carries_a_new_request_id(client: TestClient) -> None:
    first = client.get("/health").headers["X-Request-ID"]
    second = client.get("/health").headers["X-Request-ID"]
    assert len(first) == 32
    assert first != second


@pytest.mark.parametrize(
    ("sent", "echoed"),
    [("trace-42.a_b", True), ("bad id\nwith newline", False), ("x" * 65, False)],
)
def test_a_well_formed_caller_id_is_kept(client: TestClient, sent: str, echoed: bool) -> None:
    returned = client.get("/health", headers={"X-Request-ID": sent}).headers["X-Request-ID"]
    assert (returned == sent) is echoed


def test_one_access_line_per_request(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="app.access"):
        response = client.get("/documents/missing/file")
    [record] = [r for r in caplog.records if r.name == "app.access"]
    assert record.__dict__["status"] == 404
    assert record.__dict__["path"] == "/documents/missing/file"
    assert record.__dict__["method"] == "GET"
    assert record.__dict__["duration_ms"] >= 0
    assert response.headers["X-Request-ID"]


def test_the_access_line_records_the_visitor_address(
    client: TestClient, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLIENT_IP_HEADER", "CF-Connecting-IP")
    get_settings.cache_clear()
    with caplog.at_level(logging.INFO, logger="app.access"):
        client.get("/health/live", headers={"CF-Connecting-IP": "198.51.100.1"})
    [record] = [r for r in caplog.records if r.name == "app.access"]
    assert record.__dict__["client_ip"] == "198.51.100.1"


def test_library_loggers_are_routed_through_ours(monkeypatch: pytest.MonkeyPatch) -> None:
    library = logging.getLogger("huggingface_hub")
    monkeypatch.setattr(library, "handlers", [logging.StreamHandler()])
    monkeypatch.setattr(library, "propagate", False)

    adopt_library_loggers()

    assert (library.handlers, library.propagate) == ([], True)


def test_uvicorn_color_message_is_not_repeated() -> None:
    line = json.loads(JsonFormatter().format(make_record(color_message="\x1b[36mhi\x1b[0m")))
    assert "color_message" not in line


def test_fastembed_warnings_reach_our_handler(caplog: pytest.LogCaptureFixture) -> None:
    adopt_library_loggers()

    with caplog.at_level(logging.INFO, logger="fastembed"):
        loguru_logger.info("too chatty")
        loguru_logger.warning("model file missing")

    assert [(r.name, r.levelname, r.message) for r in caplog.records] == [
        ("fastembed", "WARNING", "model file missing")
    ]
