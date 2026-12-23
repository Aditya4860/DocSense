  # DocSense

RAG question answering over PDFs with page-level citations and a measured-quality evaluation dashboard.
Monorepo: `backend/` (FastAPI, Python 3.11) and `frontend/` (Next.js 15, TypeScript).
The full spec (architecture, API contract, UI spec, phases with acceptance checks) is in PLAN.md.
Progress and the resume point live in PROGRESS.md.

## Stack
- Backend: Python 3.11, FastAPI, uv, pydantic-settings, SQLModel (SQLite), Qdrant (server or embedded), rank-bm25
- Ingestion: PyMuPDF (text), pdfplumber (tables to Markdown), pytesseract (OCR for pages under 50 chars)
- Models: `BAAI/bge-small-en-v1.5` embeddings, `BAAI/bge-reranker-base` cross-encoder (fastembed on ONNX Runtime, CPU)
- LLM: provider interface in `backend/app/llm/` with OpenAI-compatible and Anthropic adapters, chosen by `LLM_PROVIDER`
- Frontend: Next.js App Router, Tailwind, shadcn/ui, lucide-react, react-pdf, Recharts, TanStack Query, next-themes, sonner
- Ops: Docker Compose (qdrant, backend, frontend), GitHub Actions, pytest, ruff, mypy, eslint, tsc
- Deploy: backend on Render free (`render.yaml`, hybrid mode, samples baked in), frontend on Vercel

## Folder layout
```
backend/app/        main.py config.py db.py models.py vector_store.py visitors.py rate_limit.py
                    client_ip.py expiry.py observability.py
backend/app/api/    documents.py chat.py eval.py health.py
backend/app/ingest/ parser.py chunker.py headers.py embedder.py indexer.py startup.py load_samples.py
backend/app/retrieval/ vector.py bm25.py hybrid.py pipeline.py reranker.py rewrite.py synonyms.py
backend/app/llm/    base.py openai_compat.py anthropic.py prompts.py
backend/app/answer/ generator.py citations.py guardrails.py
backend/eval/       run.py metrics.py testset.py config.py index.py llm_calls.py restatements.py
                    snapshot.py gate.py configs/*.yaml
backend/data/       samples/ (preloaded PDFs) testset.jsonl synonyms.yaml restatements.jsonl
                    eval_snapshot.json
backend/tests/      pytest suite (LLM always mocked)
backend/storage/    runtime data: SQLite, uploads, BM25 index, embedded Qdrant (git-ignored)
frontend/src/app/   page.tsx (chat) documents/ eval/
frontend/src/components/ chat/ documents/ sources/ eval/ ui/ (shadcn)
frontend/src/lib/   api.ts types.ts sse.ts queries.ts visitor.ts
```

## Commands
- Backend: `cd backend && uv run uvicorn app.main:app --reload`
- Backend tests: `cd backend && uv run pytest`
- Backend lint: `cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy`
- Frontend: `cd frontend && pnpm dev`
- Frontend checks: `cd frontend && pnpm lint && pnpm tsc --noEmit && pnpm build`
- Everything: `docker compose up --build`
- Load sample PDFs: `cd backend && uv run python -m app.ingest.load_samples`
- Eval: `cd backend && uv run python -m eval.run --config configs/hybrid_rerank.yaml`
- Restate test questions for the `_restate` configs (Groq refills one request every 14.4 min):
  `cd backend && uv run python -m eval.restatements --model openai/gpt-oss-20b --limit 1`
- Refresh the demo's dashboard data: `cd backend && uv run python -m eval.snapshot export data/eval_snapshot.json`

Local dev without Docker: leave `QDRANT_URL` empty and Qdrant runs embedded under `backend/storage/qdrant`
(one process at a time can open it, so stop the API before running eval scripts in that mode).

## Workflow rules
- Work through every phase in PLAN.md in order without stopping to ask, unless blocked by something only
  the user can provide (an API key, a choice of document domain).
- At the end of each phase, run that phase's acceptance checks. If they fail, fix and re-run until they pass.
  Never move on with failing checks.
- When a phase passes: git commit with a clear message, tick the phase off in PROGRESS.md, start the next phase.
- If context runs out, write what is done and what is next into PROGRESS.md so work can resume from it.
- Keep the UI clean and polished per the UI spec in PLAN.md. Do not skip the evaluation dashboard.
- When all phases pass, give a short summary and the exact commands to run the app.

## Code rules
- Retrieval logic in plain Python (no LangChain/LlamaIndex chains). Small libraries are fine.
- Every LLM call goes through `backend/app/llm/` so the provider can be swapped by config.
- All config through environment variables, read in `backend/app/config.py`. Never hard-code keys.
  Keep `.env.example` updated.
- Type hints everywhere; `ruff` and `mypy` (strict) must pass for backend, `eslint` and `tsc --noEmit` for frontend.
- Every new backend module gets pytest tests. Mock the LLM in unit tests.
- Frontend: Tailwind + shadcn/ui only, no other component libraries. Follow the UI spec in PLAN.md.
- Keep functions small. No dead code, no commented-out code.
- After each phase, update README.md's "Status" section.
