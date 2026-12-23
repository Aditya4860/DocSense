"""Application settings, read from environment variables (and `.env` files)."""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from limits import parse
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

LLMProvider = Literal["openai_compat", "anthropic"]
RetrievalMode = Literal["vector", "hybrid", "hybrid_rerank"]

BACKEND_DIR = Path(__file__).resolve().parent.parent


def split_origins(text: str) -> list[object]:
    text = text.strip()
    if not text.startswith("["):
        return list(text.split(","))
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"not a valid JSON list: {text}") from exc
    return parsed if isinstance(parsed, list) else [parsed]


def clean_origin(item: object) -> str:
    """An origin is scheme and host only: a trailing slash would never match a browser's."""
    origin = str(item).strip().strip("\"'").rstrip("/")
    if not origin.startswith(("http://", "https://")):
        raise ValueError(f"{origin!r} is not an address like https://docsense.vercel.app")
    return origin


class Settings(BaseSettings):
    """All runtime configuration. Field names map to upper-case env vars."""

    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_provider: LLMProvider = "openai_compat"
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = ""
    judge_model: str = ""
    # Model that restates each question in the documents' technical terms before search, so
    # everyday wording finds the right passage (README, "Design decisions"). Empty: off.
    restate_model: str = ""
    llm_effort: Literal["", "low", "medium", "high", "xhigh", "max"] = ""
    llm_timeout: float = Field(default=30.0, gt=0)
    llm_max_retries: int = Field(default=1, ge=0)
    llm_price_input_per_mtok: float = 0.0
    llm_price_output_per_mtok: float = 0.0
    cost_currency: str = "USD"

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    reranker_model: str = "BAAI/bge-reranker-base"
    # ONNX model files (fastembed) are downloaded here once.
    model_cache_dir: Path = BACKEND_DIR / ".models"
    # CPU threads per model; 0 lets ONNX Runtime use every core. Set 1 on a fractional-CPU host.
    model_threads: int = Field(default=0, ge=0)
    # Passages embedded per model call while indexing an upload: 16 is ~3x faster than 1 on
    # several cores; on one thread they are as fast and 1 needs ~70 MB less (a 512 MB host).
    embed_batch_size: int = Field(default=16, gt=0)

    qdrant_url: str = ""
    qdrant_api_key: SecretStr = SecretStr("")
    qdrant_collection: str = "docsense_chunks"

    retrieval_mode: RetrievalMode = "hybrid_rerank"
    chunk_size: int = Field(default=512, gt=0)
    chunk_overlap: int = Field(default=64, ge=0)
    top_k: int = Field(default=5, gt=0)
    rerank_pool: int = Field(default=20, gt=0)
    # Decline with no LLM call when the best reranker score is under this; 0 (off) by default,
    # because everyday wording of in-scope questions can score near 0 (README, "What failed").
    rerank_min_score: float = Field(default=0.0, ge=0, le=1)
    # Everyday phrases mapped to the documents' terms, added to search queries; empty turns it off.
    synonyms_file: Path | None = BACKEND_DIR / "data" / "synonyms.yaml"

    eval_request_interval: float = Field(default=0.0, ge=0)
    eval_concurrency: int = Field(default=1, ge=1)

    tesseract_cmd: str = "tesseract"

    storage_dir: Path = BACKEND_DIR / "storage"
    samples_dir: Path = BACKEND_DIR / "data" / "samples"
    max_upload_mb: int = Field(default=20, gt=0)
    # Uploads with more pages are refused at once; 0 means no limit.
    max_upload_pages: int = Field(default=0, ge=0)
    # Browser origins allowed to call the API: comma-separated or a JSON list.
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]
    # The public demo: samples read-only, no eval runs, and each browser gets a private space
    # (app/visitors.py) for its own uploads and conversations.
    demo_mode: bool = False
    # Demo mode: uploads one browser may keep at a time (0 turns uploads off), and minutes until
    # a visitor's upload, or a conversation untouched that long, is deleted.
    visitor_max_documents: int = Field(default=3, ge=0)
    visitor_ttl_minutes: int = Field(default=120, gt=0)
    # Demo mode: uploads per client address.
    upload_rate_limit: str = "10/hour"
    rate_limit: str = "20/minute"
    # Request header holding the visitor's address, set by a proxy the client cannot bypass
    # (CF-Connecting-IP behind Cloudflare). Empty: use the connection's address.
    client_ip_header: str = ""
    load_samples_on_startup: bool = False
    warm_models: bool = True
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "text"] = "json"

    @field_validator("synonyms_file", mode="before")
    @classmethod
    def _empty_means_off(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("storage_dir", "samples_dir", "model_cache_dir", "synonyms_file")
    @classmethod
    def _anchor_relative_paths(cls, path: Path | None) -> Path | None:
        """Relative paths are taken from the backend folder, whatever the working dir."""
        if path is None or path.is_absolute():
            return path
        return BACKEND_DIR / path

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_origins(cls, value: object) -> list[str]:
        """Accept `https://a.app, https://b.app` as well as `["https://a.app"]`."""
        items = split_origins(value) if isinstance(value, str) else value
        if not isinstance(items, list):
            raise ValueError("expected addresses such as https://docsense.vercel.app")
        return [clean_origin(item) for item in items if str(item).strip()]

    @field_validator("client_ip_header")
    @classmethod
    def _header_name(cls, value: str) -> str:
        name = value.strip()
        if name and not re.fullmatch(r"[A-Za-z0-9-]+", name):
            raise ValueError(f"{name!r} is not a header name like CF-Connecting-IP")
        return name

    @field_validator("rate_limit", "upload_rate_limit")
    @classmethod
    def _parseable_rate_limit(cls, value: str) -> str:
        parse(value)  # raises ValueError for strings such as "20 a minute"
        return value

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.storage_dir / 'docsense.db'}"

    @property
    def uploads_dir(self) -> Path:
        return self.storage_dir / "uploads"

    @property
    def bm25_path(self) -> Path:
        return self.storage_dir / "bm25" / f"{self.qdrant_collection}.pkl"

    @property
    def qdrant_path(self) -> Path:
        """On-disk location for embedded Qdrant, used when `qdrant_url` is empty."""
        return self.storage_dir / "qdrant"

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_model)


@lru_cache
def get_settings() -> Settings:
    return Settings()
