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


@router.get("/health")
async def health() -> HealthResponse:
    qdrant_ok = await asyncio.to_thread(qdrant_reachable)
    return HealthResponse(
        status="ok",
        qdrant="ok" if qdrant_ok else "unreachable",
        llm=await llm_state(),
        demo_mode=get_settings().demo_mode,
    )
