"""FastAPI application factory."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded

from app.api import chat, documents, eval, health
from app.config import get_settings
from app.db import init_db
from app.expiry import expire_periodically
from app.ingest.startup import resume_ingestion
from app.observability import (
    REQUEST_ID_HEADER,
    RequestContextMiddleware,
    adopt_library_loggers,
    configure_logging,
)
from app.rate_limit import limiter, rate_limit_exceeded
from app.retrieval.pipeline import warm_up
from app.vector_store import close_qdrant
from eval.run import fail_interrupted_runs


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    init_db()
    fail_interrupted_runs()
    if settings.warm_models:
        await asyncio.to_thread(warm_up)
        adopt_library_loggers()
    resume_ingestion(include_samples=settings.load_samples_on_startup)
    expiry = asyncio.create_task(expire_periodically()) if settings.demo_mode else None
    yield
    if expiry is not None:
        expiry.cancel()
    close_qdrant()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="DocSense API", version="0.1.0", lifespan=lifespan)
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER],
    )
    # Added last, so it is outermost: preflight and error responses get an id and a log line too.
    app.add_middleware(RequestContextMiddleware)
    app.include_router(health.router)
    app.include_router(documents.router)
    app.include_router(chat.router)
    app.include_router(eval.router)
    return app


# uvicorn has configured its loggers by the time it imports this module; take them over.
configure_logging(get_settings().log_level, json_lines=get_settings().log_format == "json")
app = create_app()
