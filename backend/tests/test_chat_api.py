from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.answer import generator
from app.config import get_settings
from app.llm.prompts import NOT_COVERED
from app.retrieval import pipeline
from app.retrieval.synonyms import Synonyms, get_synonyms
from tests.helpers import (
    RUNNING_HEADER,
    FakeLLM,
    FakeReranker,
    build_running_header_pdf,
    parse_sse,
)

pytestmark = pytest.mark.usefixtures("fake_models")

QUESTION = "What is the minimum password length?"
Events = list[tuple[str, dict[str, Any]]]


@pytest.fixture
def llm(monkeypatch: pytest.MonkeyPatch) -> FakeLLM:
    fake = FakeLLM("Passwords need at least 8 characters [1]. Also see [9].")
    monkeypatch.setattr(generator, "get_llm", lambda: fake)
    monkeypatch.setattr(pipeline, "get_reranker", FakeReranker)
    return fake


@pytest.fixture
def ready_client(client: TestClient, fixture_pdf: Path) -> TestClient:
    upload = ("guide.pdf", fixture_pdf.read_bytes(), "application/pdf")
    assert client.post("/documents", files=[("files", upload)]).status_code == 202
    return client


def ask(client: TestClient, question: str, **extra: str) -> Events:
    response = client.post("/chat", json={"question": question, **extra})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    return parse_sse(response.text)


def steps(events: Events) -> list[str]:
    return [data["step"] for name, data in events if name == "status"]


def test_chat_streams_status_sources_tokens_and_done(
    ready_client: TestClient, llm: FakeLLM
) -> None:
    events = ask(ready_client, QUESTION)

    names = [name for name, _ in events]
    assert steps(events) == ["searching", "reranking", "writing"]
    assert names.index("sources") < names.index("token") < names.index("done") == len(names) - 1
    top = dict(events)["sources"]["sources"][0]
    assert (top["n"], top["document_name"], top["page"]) == (1, "guide.pdf", 2)
    assert "Minimum length" in top["snippet"]
    done = events[-1][1]
    assert done["answer"] == "Passwords need at least 8 characters [1]. Also see."
    assert done["cited"] == [1]
    assert not done["not_covered"]
    assert (done["input_tokens"], done["output_tokens"]) == (120, 30)
    assert done["latency_ms"] >= 0
    assert "[9]" not in llm.calls[0][1].content


def test_answer_is_saved_with_sources_and_feedback(ready_client: TestClient, llm: FakeLLM) -> None:
    done = ask(ready_client, QUESTION)[-1][1]
    url = f"/conversations/{done['conversation_id']}"

    assert [c["title"] for c in ready_client.get("/conversations").json()] == [QUESTION]
    messages = ready_client.get(url).json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[1]["id"] == done["message_id"]
    assert messages[1]["sources"][0]["page"] == 2
    rating = {"message_id": done["message_id"], "rating": "up"}
    assert ready_client.post("/feedback", json=rating).status_code == 204
    assert ready_client.get(url).json()["messages"][1]["feedback"] == 1


def test_follow_up_is_rewritten_before_searching(ready_client: TestClient, llm: FakeLLM) -> None:
    first = ask(ready_client, QUESTION)[-1][1]
    llm.answer = "What is the maximum password length?"

    events = ask(ready_client, "And the maximum?", conversation_id=first["conversation_id"])

    assert steps(events)[:2] == ["rewriting", "searching"]
    assert events[1][1]["query"] == "What is the maximum password length?"
    assert len(llm.calls) == 3  # first answer, rewrite, second answer
    assert "Latest question: And the maximum?" in llm.calls[1][1].content


def test_with_a_restate_model_search_also_gets_the_question_in_the_documents_terms(
    ready_client: TestClient, llm: FakeLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RESTATE_MODEL", "small-model")
    get_settings.cache_clear()
    restated = "What is the minimum length of a memorized secret?"
    models = {"": llm, "small-model": FakeLLM(restated)}
    monkeypatch.setattr(generator, "get_llm", lambda model="": models[model])
    keyword_inputs: list[str] = []
    original = pipeline.keyword_query

    def spy(query: str, synonyms: Synonyms | None) -> str:
        keyword_inputs.append(query)
        return original(query, synonyms)

    monkeypatch.setattr(pipeline, "keyword_query", spy)

    events = ask(ready_client, QUESTION)

    assert steps(events)[:2] == ["rewriting", "searching"]
    assert events[1][1]["query"] == QUESTION
    assert models["small-model"].calls[0][1].content == QUESTION
    assert keyword_inputs == [f"{QUESTION} {restated}"] * 2  # keyword search, then the reranker
    assert len(llm.calls) == 1
    assert events[-1][1]["input_tokens"] == 120  # the answer's tokens only


def test_with_a_threshold_weak_retrieval_is_declined_without_calling_the_llm(
    ready_client: TestClient, llm: FakeLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RERANK_MIN_SCORE", "0.2")
    get_settings.cache_clear()
    monkeypatch.setattr(pipeline, "get_reranker", lambda: FakeReranker(fixed=0.01))

    events = ask(ready_client, "What is the boiling point of mercury?")

    assert dict(events)["sources"] == {"sources": []}
    done = events[-1][1]
    assert done["answer"] == NOT_COVERED
    assert done["not_covered"]
    assert llm.calls == []


def test_without_a_threshold_a_low_rerank_score_still_reaches_the_llm(
    ready_client: TestClient, llm: FakeLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RERANK_MIN_SCORE", "0")
    get_settings.cache_clear()
    monkeypatch.setattr(pipeline, "get_reranker", lambda: FakeReranker(fixed=0.0007))

    done = ask(ready_client, "What counts as a session after someone logs in?")[-1][1]

    assert len(llm.calls) == 1
    assert not done["not_covered"]
    assert done["cited"] == [1]


def test_a_synonym_list_expands_what_the_reranker_scores(
    ready_client: TestClient, llm: FakeLLM, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "list.yaml").write_text("minimum length: [how short]\n", encoding="utf-8")
    monkeypatch.setenv("SYNONYMS_FILE", str(tmp_path / "list.yaml"))
    get_settings.cache_clear()
    get_synonyms.cache_clear()
    reranker = FakeReranker()
    monkeypatch.setattr(pipeline, "get_reranker", lambda: reranker)

    ask(ready_client, "How short can a password be?")

    assert reranker.queries == ["How short can a password be? minimum length"]


def test_llm_not_covered_reply_is_flagged(ready_client: TestClient, llm: FakeLLM) -> None:
    llm.answer = NOT_COVERED

    done = ask(ready_client, QUESTION)[-1][1]

    assert done["not_covered"]
    assert done["cited"] == []


def test_missing_llm_configuration_streams_an_error(ready_client: TestClient) -> None:
    events = ask(ready_client, QUESTION)

    assert [name for name, _ in events] == ["error"]
    assert "LLM_MODEL" in events[0][1]["message"]


def test_unknown_ids_return_404(client: TestClient) -> None:
    assert client.post("/chat", json={"question": "hi", "conversation_id": "x"}).status_code == 404
    assert client.get("/conversations/x").status_code == 404
    assert client.delete("/conversations/x").status_code == 404
    assert client.post("/feedback", json={"message_id": "x", "rating": "up"}).status_code == 404


def test_delete_conversation_removes_it(ready_client: TestClient, llm: FakeLLM) -> None:
    done = ask(ready_client, QUESTION)[-1][1]

    assert ready_client.delete(f"/conversations/{done['conversation_id']}").status_code == 204
    assert ready_client.get("/conversations").json() == []


def test_questions_beyond_the_rate_limit_get_429(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RATE_LIMIT", "2/minute")
    get_settings.cache_clear()
    for _ in range(2):
        assert client.post("/chat", json={"question": QUESTION}).status_code == 200

    response = client.post("/chat", json={"question": QUESTION})

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"
    assert response.json()["detail"].startswith("Too many questions")
    assert client.get("/conversations").status_code == 200, "only asking is limited"


def test_behind_cloudflare_a_forged_forwarding_header_does_not_reset_the_limit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RATE_LIMIT", "2/minute")
    monkeypatch.setenv("CLIENT_IP_HEADER", "CF-Connecting-IP")
    get_settings.cache_clear()
    visitor = {"CF-Connecting-IP": "198.51.100.1"}
    for _ in range(2):
        assert client.post("/chat", json={"question": QUESTION}, headers=visitor).status_code == 200

    forged = visitor | {"X-Forwarded-For": "203.0.113.7"}
    assert client.post("/chat", json={"question": QUESTION}, headers=forged).status_code == 429
    other = {"CF-Connecting-IP": "198.51.100.2"}
    assert client.post("/chat", json={"question": QUESTION}, headers=other).status_code == 200


def test_an_unreadable_rate_limit_is_rejected_at_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RATE_LIMIT", "20 a minute")
    get_settings.cache_clear()

    with pytest.raises(ValidationError, match="rate_limit"):
        get_settings()


def test_snippets_leave_out_running_headers_and_page_numbers(
    client: TestClient, llm: FakeLLM, tmp_path: Path
) -> None:
    pdf = build_running_header_pdf(tmp_path / "guide.pdf").read_bytes()
    assert client.post("/documents", files=[("files", ("guide.pdf", pdf, "application/pdf"))])

    events = ask(client, "What are the rules for passkeys?")

    sources = next(data["sources"] for name, data in events if name == "sources")
    assert sources
    assert all(s["snippet"].startswith("This page sets out the rules for") for s in sources)
    assert not any(RUNNING_HEADER in s["snippet"] for s in sources)
