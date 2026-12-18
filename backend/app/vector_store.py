"""Shared Qdrant client: a server when QDRANT_URL is set, otherwise embedded on disk."""

from functools import lru_cache

from qdrant_client import QdrantClient

from app.config import get_settings


@lru_cache
def get_qdrant() -> QdrantClient:
    settings = get_settings()
    if settings.qdrant_url:
        api_key = settings.qdrant_api_key.get_secret_value() or None
        return QdrantClient(url=settings.qdrant_url, api_key=api_key, timeout=10)
    settings.qdrant_path.mkdir(parents=True, exist_ok=True)
    return QdrantClient(path=str(settings.qdrant_path))


def qdrant_reachable() -> bool:
    try:
        get_qdrant().get_collections()
    except Exception:
        return False
    return True
