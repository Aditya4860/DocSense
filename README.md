# DocSense

Upload PDFs, ask questions, get answers with page-level citations, and see measured retrieval and answer
quality on an evaluation dashboard.

## Quick start

```bash
cp .env.example .env        # add an LLM key and model
docker compose up --build   # http://localhost:3000
```

Without Docker:

```bash
cd backend && uv sync && uv run uvicorn app.main:app --reload   # API on :8000
cd frontend && pnpm install && pnpm dev                         # UI on :3000
```

## Status

- Phase 0 (scaffold): done. FastAPI `/health` (Qdrant and LLM state), Next.js app with Tailwind and
  shadcn/ui showing live backend status, Docker Compose, CI for lint, types and tests.
