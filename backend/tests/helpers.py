"""Test helpers shared across modules."""

from app.config import get_settings
from app.db import get_engine
from app.vector_store import get_qdrant


def reset_caches() -> None:
    """Drop cached settings and clients so the next call re-reads the environment."""
    if get_qdrant.cache_info().currsize:
        get_qdrant().close()
    for cached in (get_settings, get_engine, get_qdrant):
        cached.cache_clear()
