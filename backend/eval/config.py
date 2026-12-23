"""Evaluation configs: one YAML file per experiment in `eval/configs/`."""

from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from app.config import RetrievalMode

EVAL_DIR = Path(__file__).resolve().parent
CONFIG_DIR = EVAL_DIR / "configs"


class EvalConfig(BaseModel):
    """What to vary between runs. `llm`: "" means LLM_MODEL, null means retrieval only."""

    name: str
    label: str = ""
    description: str = ""
    chunk_size: int = Field(gt=0)
    chunk_overlap: int = Field(default=64, ge=0)
    retrieval_mode: RetrievalMode
    top_k: int = Field(default=5, gt=0)
    rerank_pool: int = Field(default=20, gt=0)
    embedding_model: str
    # Expand queries with the SYNONYMS_FILE list (when one is set).
    synonyms: bool = True
    # Restate each question with this model before searching, as RESTATE_MODEL does in the chat
    # (eval/restatements.py); empty: off.
    restate_model: str = ""
    llm: str | None = ""


def config_names() -> list[str]:
    return sorted(path.stem for path in CONFIG_DIR.glob("*.yaml"))


def config_path(name_or_path: str) -> Path:
    """Find a config by name (`hybrid`), by path, or by path relative to `eval/`."""
    for path in (Path(name_or_path), EVAL_DIR / name_or_path, CONFIG_DIR / f"{name_or_path}.yaml"):
        if path.is_file():
            return path
    raise FileNotFoundError(f"No eval config named {name_or_path!r}. Known: {config_names()}")


def load_config(name_or_path: str) -> EvalConfig:
    path = config_path(name_or_path)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return EvalConfig.model_validate({"name": path.stem, **data})
