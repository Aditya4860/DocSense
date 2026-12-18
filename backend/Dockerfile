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
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/app/.cache/huggingface \
    HF_HUB_DISABLE_PROGRESS_BARS=1 \
    STORAGE_DIR=/app/storage
RUN mkdir -p /app/storage /app/.cache/huggingface && chown -R app:app /app/storage /app/.cache
USER app
# Bake the models into the image: no download at start, nor on every restart of a host whose
# disk is not persistent (Hugging Face Spaces). Other models set at runtime download on first use.
ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
ARG RERANKER_MODEL=BAAI/bge-reranker-base
RUN python -c "import sys; from sentence_transformers import CrossEncoder, SentenceTransformer; \
SentenceTransformer(sys.argv[1]); CrossEncoder(sys.argv[2])" "$EMBEDDING_MODEL" "$RERANKER_MODEL"
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
