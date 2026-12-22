"""Liveness endpoint reporting the state of dependencies."""

import asyncio
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.config import get_settings
from app.llm.base import llm_state
from app.vector_store import qdrant_reachable

router = APIRouter(tags=["health"])

DependencyState = Literal["ok", "unreachable", "not_configured"]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    qdrant: DependencyState
    llm: DependencyState
    demo_mode: bool
    max_upload_mb: int
    # 0: no page limit.
    max_upload_pages: int
    # Demo mode: uploads one browser may keep, and minutes until they are deleted.
    visitor_max_documents: int
    visitor_ttl_minutes: int


@router.get("/health")
async def health() -> HealthResponse:
    settings = get_settings()
    qdrant_ok = await asyncio.to_thread(qdrant_reachable)
    return HealthResponse(
        status="ok",
        qdrant="ok" if qdrant_ok else "unreachable",
        llm=await llm_state(),
        demo_mode=settings.demo_mode,
        max_upload_mb=settings.max_upload_mb,
        max_upload_pages=settings.max_upload_pages,
        visitor_max_documents=settings.visitor_max_documents,
        visitor_ttl_minutes=settings.visitor_ttl_minutes,
    )


@router.get("/health/live")
def live() -> dict[str, str]:
    """For a host's health checks: answers at once, without asking Qdrant or the LLM provider."""
    return {"status": "ok"}
