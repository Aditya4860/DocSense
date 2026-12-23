# syntax=docker/dockerfile:1

FROM python:3.11-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.14 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
COPY app ./app
COPY eval ./eval
COPY data ./data

FROM python:3.11-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 app
WORKDIR /app
COPY --from=builder --chown=app:app /app /app
# OMP_THREAD_LIMIT: Tesseract (built with OpenMP) otherwise starts a thread per CPU the machine has,
# and under a CPU quota such as Render's 0.1 those threads spin and starve each other: one page took
# 226 s instead of 19 s at 0.1 CPU on a 4-CPU CI runner.
ENV PATH="/app/.venv/bin:$PATH" \
    OMP_THREAD_LIMIT=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/app/.cache/huggingface \
    MODEL_CACHE_DIR=/app/.models \
    STORAGE_DIR=/app/storage
RUN mkdir -p /app/storage /app/.models /app/.cache/huggingface \
    && chown -R app:app /app/storage /app/.models /app/.cache
USER app
# Bake the models into the image: no download at start, nor on every restart of a host whose
# disk is not persistent. BAKE_RERANKER=false leaves out the 1 GB reranker for a host too small
# to run it (RETRIEVAL_MODE=hybrid). BAKE_SAMPLES=true also indexes the sample PDFs into embedded
# Qdrant and imports the measured evaluation runs, so a read-only demo starts ready.
ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
ARG RERANKER_MODEL=BAAI/bge-reranker-base
ARG BAKE_RERANKER=true
ARG BAKE_SAMPLES=false
RUN python -c "from app.ingest.embedder import get_embedder; from app.ingest.chunker import \
get_tokenizer; get_embedder(); get_tokenizer()" \
    && if [ "$BAKE_RERANKER" = "true" ]; then \
        python -c "from app.retrieval.reranker import get_reranker; get_reranker()"; fi \
    && if [ "$BAKE_SAMPLES" = "true" ]; then \
        QDRANT_URL= python -m app.ingest.load_samples \
        && python -m eval.snapshot import data/eval_snapshot.json; fi
EXPOSE 8000
# PORT is set by hosts such as Render; 8000 otherwise (docker compose).
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
