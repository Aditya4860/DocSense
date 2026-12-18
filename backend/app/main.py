"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import chat, documents, eval, health
from app.config import get_settings
from app.db import init_db
from app.vector_store import close_qdrant
from eval.run import fail_interrupted_runs


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_db()
    fail_interrupted_runs()
    yield
    close_qdrant()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="DocSense API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(documents.router)
    app.include_router(chat.router)
    app.include_router(eval.router)
    return app


app = create_app()
