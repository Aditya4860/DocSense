"""Application settings, read from environment variables (and `.env` files)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from limits import parse
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LLMProvider = Literal["openai_compat", "anthropic"]
RetrievalMode = Literal["vector", "hybrid", "hybrid_rerank"]

BACKEND_DIR = Path(__file__).resolve().parent.parent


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

    qdrant_url: str = ""
    qdrant_api_key: SecretStr = SecretStr("")
    qdrant_collection: str = "docsense_chunks"

    retrieval_mode: RetrievalMode = "hybrid_rerank"
    chunk_size: int = Field(default=512, gt=0)
    chunk_overlap: int = Field(default=64, ge=0)
    top_k: int = Field(default=5, gt=0)
    rerank_pool: int = Field(default=20, gt=0)
    rerank_min_score: float = 0.2

    eval_request_interval: float = Field(default=0.0, ge=0)
    eval_concurrency: int = Field(default=1, ge=1)

    tesseract_cmd: str = "tesseract"

    storage_dir: Path = BACKEND_DIR / "storage"
    samples_dir: Path = BACKEND_DIR / "data" / "samples"
    max_upload_mb: int = Field(default=20, gt=0)
    cors_origins: list[str] = ["http://localhost:3000"]
    demo_mode: bool = False
    rate_limit: str = "20/minute"
    load_samples_on_startup: bool = False
    warm_models: bool = True
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "text"] = "json"

    @field_validator("storage_dir", "samples_dir", "model_cache_dir")
    @classmethod
    def _anchor_relative_paths(cls, path: Path) -> Path:
        """Relative paths are taken from the backend folder, whatever the working dir."""
        return path if path.is_absolute() else BACKEND_DIR / path

    @field_validator("rate_limit")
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
