"""Demo mode: each visitor's uploads and conversations are private (app/visitors.py)."""

import asyncio
import hashlib
from collections.abc import AsyncIterator, Coroutine, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlmodel import Session, select

from app import main
from app.answer import generator
from app.answer.generator import Event
from app.api import chat
from app.config import get_settings
from app.db import get_engine
from app.expiry import expire_visitor_data
from app.llm.base import ChatMessage
from app.main import create_app
from app.models import Document, DocumentStatus, utcnow
from app.retrieval import pipeline
from tests.helpers import FakeLLM, FakeReranker, parse_sse

pytestmark = pytest.mark.usefixtures("fake_models")

ALICE = "alice-0123456789abcdef"
BOB = "bob-0123456789abcdef"
QUESTION = "What is the minimum password length?"
Events = list[tuple[str, dict[str, Any]]]


def as_visitor(visitor: str | None) -> dict[str, str]:
    return {} if visitor is None else {"X-Visitor-Id": visitor}


def configure(monkeypatch: pytest.MonkeyPatch, **env: str) -> None:
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()


def upload(client: TestClient, name: str, pdf: bytes, visitor: str | None = None) -> Response:
    files = [("files", (name, pdf, "application/pdf"))]
    return client.post("/documents", files=files, headers=as_visitor(visitor))


def names(client: TestClient, visitor: str | None = None) -> set[str]:
    return {d["name"] for d in client.get("/documents", headers=as_visitor(visitor)).json()}


def ask(client: TestClient, visitor: str | None, document_ids: list[str] | None = None) -> Events:
    body = {"question": QUESTION, "document_ids": document_ids}
    response = client.post("/chat", json=body, headers=as_visitor(visitor))
    assert response.status_code == 200
    return parse_sse(response.text)


def source_names(events: Events) -> set[str]:
    return {source["document_name"] for source in dict(events)["sources"]["sources"]}


@pytest.fixture
def pdf(fixture_pdf: Path) -> bytes:
    return fixture_pdf.read_bytes()


@pytest.fixture
def demo(client: TestClient, pdf: bytes, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """A shared document, uploaded before the API switched to demo mode."""
    assert upload(client, "shared.pdf", pdf).status_code == 202
    configure(monkeypatch, DEMO_MODE="true")
    return client


@pytest.fixture
def shared_id(demo: TestClient) -> str:
    return str(demo.get("/documents").json()[0]["id"])


@pytest.fixture
def llm(monkeypatch: pytest.MonkeyPatch) -> FakeLLM:
    fake = FakeLLM()
    monkeypatch.setattr(generator, "get_llm", lambda: fake)
    monkeypatch.setattr(pipeline, "get_reranker", FakeReranker)
    return fake


def test_each_visitor_sees_the_shared_documents_and_only_their_own(
    demo: TestClient, pdf: bytes
) -> None:
    assert upload(demo, "mine.pdf", pdf, ALICE).status_code == 202

    assert names(demo, ALICE) == {"shared.pdf", "mine.pdf"}
    assert names(demo, BOB) == {"shared.pdf"}
    assert names(demo) == {"shared.pdf"}
    listed = {d["name"]: d for d in demo.get("/documents", headers=as_visitor(ALICE)).json()}
    assert listed["shared.pdf"]["expires_at"] is None
    mine = listed["mine.pdf"]
    lifetime = datetime.fromisoformat(mine["expires_at"]) - datetime.fromisoformat(
        mine["created_at"]
    )
    assert lifetime == timedelta(minutes=120)


def test_only_a_hash_of_the_visitor_id_is_stored(demo: TestClient, pdf: bytes) -> None:
    upload(demo, "mine.pdf", pdf, ALICE)

    with Session(get_engine()) as session:
        stored = session.exec(select(Document.visitor).where(Document.name == "mine.pdf")).one()

    assert stored == hashlib.sha256(ALICE.encode()).hexdigest()


@pytest.mark.parametrize(
    ("visitor", "detail"),
    [
        (None, "Uploads on this demo need an X-Visitor-Id header."),
        ("short", "X-Visitor-Id is not a valid id."),
    ],
)
def test_demo_uploads_need_a_valid_visitor_id(
    demo: TestClient, pdf: bytes, visitor: str | None, detail: str
) -> None:
    response = upload(demo, "mine.pdf", pdf, visitor)

    assert (response.status_code, response.json()) == (400, {"detail": detail})
    assert names(demo) == {"shared.pdf"}


def test_a_visitor_keeps_a_few_uploads_at_a_time(
    demo: TestClient, pdf: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    configure(monkeypatch, VISITOR_MAX_DOCUMENTS="1")
    first = upload(demo, "one.pdf", pdf, ALICE)

    second = upload(demo, "two.pdf", pdf, ALICE)

    assert first.status_code == 202
    assert second.status_code == 403
    assert second.json() == {
        "detail": "You can keep 1 upload here at a time. Delete one to add another."
    }
    assert upload(demo, "two.pdf", pdf, BOB).status_code == 202
    first_id = first.json()[0]["id"]
    assert demo.delete(f"/documents/{first_id}", headers=as_visitor(ALICE)).status_code == 204
    assert upload(demo, "two.pdf", pdf, ALICE).status_code == 202


def test_uploads_can_be_turned_off(
    demo: TestClient, pdf: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    configure(monkeypatch, VISITOR_MAX_DOCUMENTS="0")

    response = upload(demo, "mine.pdf", pdf, ALICE)

    assert response.status_code == 403
    assert response.json() == {"detail": "Uploads are turned off on this demo."}


def test_visitors_delete_only_their_own_uploads(
    demo: TestClient, pdf: bytes, shared_id: str
) -> None:
    mine = upload(demo, "mine.pdf", pdf, ALICE).json()[0]["id"]

    shared = demo.delete(f"/documents/{shared_id}", headers=as_visitor(ALICE))
    assert shared.status_code == 403
    assert shared.json() == {"detail": "Shared documents can't be deleted on the public demo."}
    assert demo.delete(f"/documents/{mine}", headers=as_visitor(BOB)).status_code == 404
    assert demo.delete(f"/documents/{mine}").status_code == 404
    # The file opens by its id, an unguessable link only its visitor is shown.
    assert demo.get(f"/documents/{mine}/file").content == pdf
    assert demo.delete(f"/documents/{mine}", headers=as_visitor(ALICE)).status_code == 204
    assert demo.get(f"/documents/{mine}/file").status_code == 404


def test_demo_uploads_are_rate_limited_per_address(
    demo: TestClient, pdf: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    configure(monkeypatch, UPLOAD_RATE_LIMIT="2/hour", VISITOR_MAX_DOCUMENTS="10")

    codes = [upload(demo, f"{i}.pdf", pdf, v).status_code for i, v in enumerate([ALICE, BOB])]
    limited = upload(demo, "more.pdf", pdf, ALICE)

    assert codes == [202, 202]
    assert limited.status_code == 429
    assert limited.json() == {
        "detail": "Too many uploads from this address for now. Try again later."
    }
    assert limited.headers["retry-after"] == "3600"


def test_uploads_outside_demo_mode_are_not_rate_limited(
    client: TestClient, pdf: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    configure(monkeypatch, UPLOAD_RATE_LIMIT="1/hour")

    assert [upload(client, f"{i}.pdf", pdf).status_code for i in range(2)] == [202, 202]


@pytest.fixture
def searched(monkeypatch: pytest.MonkeyPatch) -> list[set[str] | None]:
    """The documents each question was allowed to search."""
    calls: list[set[str] | None] = []
    answer_events = generator.answer_events

    def recording(
        question: str, history: Sequence[ChatMessage], document_ids: list[str] | None
    ) -> AsyncIterator[Event]:
        calls.append(None if document_ids is None else set(document_ids))
        return answer_events(question, history, document_ids)

    monkeypatch.setattr(chat, "answer_events", recording)
    return calls


@pytest.mark.usefixtures("llm")
def test_questions_search_the_shared_documents_and_the_visitors_own(
    demo: TestClient, pdf: bytes, shared_id: str, searched: list[set[str] | None]
) -> None:
    mine = upload(demo, "mine.pdf", pdf, ALICE).json()[0]["id"]

    ask(demo, ALICE)
    ask(demo, BOB)
    ask(demo, None)

    assert searched == [{shared_id, mine}, {shared_id}, {shared_id}]


@pytest.mark.usefixtures("llm")
def test_a_question_cannot_reach_another_visitors_upload(
    demo: TestClient, pdf: bytes, shared_id: str
) -> None:
    mine = upload(demo, "mine.pdf", pdf, ALICE).json()[0]["id"]

    own = source_names(ask(demo, ALICE, document_ids=[mine]))
    blocked = source_names(ask(demo, BOB, document_ids=[mine]))
    mixed = source_names(ask(demo, BOB, document_ids=[mine, shared_id]))

    assert own == {"mine.pdf"}
    assert blocked == set()
    assert mixed == {"shared.pdf"}


@pytest.mark.usefixtures("llm")
def test_conversations_are_private_to_their_visitor(demo: TestClient) -> None:
    done = ask(demo, ALICE)[-1][1]
    conversation, message = done["conversation_id"], done["message_id"]
    alice, bob = as_visitor(ALICE), as_visitor(BOB)
    rating = {"message_id": message, "rating": "up"}
    follow_up = {"question": "And for passphrases?", "conversation_id": conversation}

    assert [c["id"] for c in demo.get("/conversations", headers=alice).json()] == [conversation]
    assert demo.get("/conversations", headers=bob).json() == []
    assert demo.get("/conversations").json() == []
    assert demo.get(f"/conversations/{conversation}", headers=bob).status_code == 404
    assert demo.post("/chat", json=follow_up, headers=bob).status_code == 404
    assert demo.post("/feedback", json=rating, headers=bob).status_code == 404
    assert demo.delete(f"/conversations/{conversation}", headers=bob).status_code == 404
    assert demo.post("/feedback", json=rating, headers=alice).status_code == 204
    assert demo.get(f"/conversations/{conversation}", headers=alice).status_code == 200


@pytest.mark.usefixtures("llm")
def test_outside_demo_mode_the_visitor_header_is_ignored(client: TestClient, pdf: bytes) -> None:
    upload(client, "mine.pdf", pdf, ALICE)
    ask(client, ALICE)

    assert names(client, BOB) == {"mine.pdf"}
    assert len(client.get("/conversations", headers=as_visitor(BOB)).json()) == 1
    document = client.get("/documents").json()[0]
    assert document["expires_at"] is None
    assert client.delete(f"/documents/{document['id']}", headers=as_visitor(BOB)).status_code == 204


@pytest.mark.usefixtures("llm")
def test_expiry_deletes_visitor_uploads_and_quiet_conversations(
    demo: TestClient, pdf: bytes
) -> None:
    upload(demo, "mine.pdf", pdf, ALICE)
    ask(demo, ALICE)
    ask(demo, None)  # a shared conversation: no visitor id
    with Session(get_engine()) as session:
        file = session.exec(select(Document.file_path).where(Document.name == "mine.pdf")).one()

    assert expire_visitor_data(utcnow() + timedelta(minutes=119)) == (0, 0)
    assert expire_visitor_data(utcnow() + timedelta(minutes=121)) == (1, 1)
    assert names(demo, ALICE) == {"shared.pdf"}
    assert not Path(file).exists()
    assert demo.get("/conversations", headers=as_visitor(ALICE)).json() == []
    assert len(demo.get("/conversations").json()) == 1


@pytest.mark.usefixtures("client")
def test_expiry_waits_for_an_upload_still_being_ingested() -> None:
    with Session(get_engine()) as session:
        busy = Document(
            name="busy.pdf",
            file_path="busy.pdf",
            size_bytes=1,
            visitor="someone",
            status=DocumentStatus.PROCESSING,
        )
        session.add(busy)
        session.commit()

    assert expire_visitor_data(utcnow() + timedelta(days=1)) == (0, 0)


@pytest.mark.parametrize("demo_mode", [True, False])
def test_the_api_deletes_expired_visitor_data_only_in_demo_mode(
    monkeypatch: pytest.MonkeyPatch, demo_mode: bool
) -> None:
    started: list[bool] = []

    def record() -> Coroutine[Any, Any, None]:
        started.append(True)
        return asyncio.sleep(0)

    monkeypatch.setattr(main, "expire_periodically", record)
    configure(monkeypatch, DEMO_MODE=str(demo_mode).lower())

    with TestClient(create_app()):
        pass

    assert started == ([True] if demo_mode else [])
