"""Sentence embeddings with normalised vectors; the model is loaded once per process."""

from collections.abc import Sequence
from functools import lru_cache
from typing import Protocol

from fastembed import TextEmbedding

from app.config import get_settings

BATCH_SIZE = 32
BGE_QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "


class Embedder(Protocol):
    @property
    def dimension(self) -> int: ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


def query_instruction(model_name: str) -> str:
    """English BGE models retrieve better when short queries carry this instruction."""
    name = model_name.lower()
    return BGE_QUERY_INSTRUCTION if "bge-" in name and "-en" in name else ""


def model_threads() -> int | None:
    """Threads per ONNX model from MODEL_THREADS; None leaves the choice to ONNX Runtime."""
    return get_settings().model_threads or None


class FastEmbedEmbedder:
    """The model run with ONNX Runtime (fastembed): same vectors as PyTorch, far less memory."""

    def __init__(self, model_name: str) -> None:
        cache_dir = str(get_settings().model_cache_dir)
        self._model = TextEmbedding(model_name, cache_dir=cache_dir, threads=model_threads())
        self._instruction = query_instruction(model_name)
        self._dimension = self._model.embedding_size

    @property
    def dimension(self) -> int:
        return self._dimension

    def _encode(self, texts: Sequence[str]) -> list[list[float]]:
        vectors = self._model.embed(list(texts), batch_size=BATCH_SIZE)
        return [[float(x) for x in row] for row in vectors]

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._encode(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._encode([self._instruction + text])[0]


def get_embedder(model_name: str = "") -> Embedder:
    """One loaded model per name for the life of the process (default: EMBEDDING_MODEL)."""
    return load_embedder(model_name or get_settings().embedding_model)


@lru_cache
def load_embedder(model_name: str) -> Embedder:
    """Cached by the resolved name, so the default and its explicit name share one model."""
    return FastEmbedEmbedder(model_name)
