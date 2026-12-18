"""Liveness endpoint reporting the state of dependencies."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.config import get_settings
from app.vector_store import qdrant_reachable

router = APIRouter(tags=["health"])

DependencyState = Literal["ok", "unreachable", "not_configured"]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    qdrant: DependencyState
    llm: DependencyState
    demo_mode: bool


@router.get("/health")
def health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status="ok",
        qdrant="ok" if qdrant_reachable() else "unreachable",
        llm="ok" if settings.llm_configured else "not_configured",
        demo_mode=settings.demo_mode,
    )
