from collections.abc import Iterable, Sequence
from typing import ClassVar

import numpy as np
import pytest

from app.config import get_settings
from app.ingest import embedder
from app.retrieval import reranker


class FakeTextEmbedding:
    created: ClassVar[list[dict[str, object]]] = []

    def __init__(self, model_name: str, **kwargs: object) -> None:
        self.created.append({"model_name": model_name, **kwargs})
        self.embedding_size = 3
        self.seen: list[str] = []

    def embed(self, documents: Sequence[str], batch_size: int) -> Iterable[np.ndarray]:
        self.seen.extend(documents)
        return (np.array([0.6, 0.8, 0.0], dtype=np.float32) for _ in documents)


class FakeCrossEncoder:
    created: ClassVar[list[dict[str, object]]] = []

    def __init__(self, model_name: str, **kwargs: object) -> None:
        self.created.append({"model_name": model_name, **kwargs})

    def rerank(self, query: str, documents: Sequence[str], batch_size: int) -> Iterable[float]:
        return iter([0.0, 6.0, -800.0][: len(documents)])


@pytest.fixture(autouse=True)
def fake_models(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeTextEmbedding.created, FakeCrossEncoder.created = [], []
    monkeypatch.setattr(embedder, "TextEmbedding", FakeTextEmbedding)
    monkeypatch.setattr(reranker, "TextCrossEncoder", FakeCrossEncoder)


def test_embedder_loads_from_the_cache_dir_with_the_configured_threads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MODEL_THREADS", "1")
    get_settings.cache_clear()

    model = embedder.FastEmbedEmbedder("BAAI/bge-small-en-v1.5")

    assert FakeTextEmbedding.created == [
        {
            "model_name": "BAAI/bge-small-en-v1.5",
            "cache_dir": str(get_settings().model_cache_dir),
            "threads": 1,
        }
    ]
    assert model.dimension == 3


def test_zero_threads_leaves_the_choice_to_onnx_runtime() -> None:
    embedder.FastEmbedEmbedder("BAAI/bge-small-en-v1.5")

    assert FakeTextEmbedding.created[0]["threads"] is None


def test_queries_carry_the_bge_instruction_and_documents_do_not() -> None:
    model = embedder.FastEmbedEmbedder("BAAI/bge-small-en-v1.5")

    assert model.embed_documents(["passage"]) == [[pytest.approx(0.6), pytest.approx(0.8), 0.0]]
    model.embed_query("question")

    seen = model._model.seen  # type: ignore[attr-defined]
    assert seen == ["passage", embedder.BGE_QUERY_INSTRUCTION + "question"]


def test_reranker_turns_logits_into_probabilities() -> None:
    scores = reranker.CrossEncoderReranker("BAAI/bge-reranker-base").score("q", ["a", "b", "c"])

    assert scores == [0.5, pytest.approx(0.99753, abs=1e-5), pytest.approx(0.0, abs=1e-300)]


def test_reranker_scores_nothing_without_texts() -> None:
    assert reranker.CrossEncoderReranker("BAAI/bge-reranker-base").score("q", []) == []


@pytest.mark.parametrize("x", [-1000.0, -5.0, 0.0, 5.0, 1000.0])
def test_sigmoid_is_symmetric_and_never_overflows(x: float) -> None:
    assert reranker.sigmoid(x) + reranker.sigmoid(-x) == pytest.approx(1.0)
