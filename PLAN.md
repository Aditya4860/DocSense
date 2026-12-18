# DocSense: Claude Code build plan

A RAG document assistant: upload PDFs, ask questions, get answers with page-level citations, and see measured quality on an evaluation dashboard.

## How to use this file

1. Create an empty folder `docsense`, run `git init`, and copy this file into it as `PLAN.md`.
2. Start Claude Code in that folder.
3. First message to Claude Code:
   > Read PLAN.md. Create CLAUDE.md from the "Project rules" section, then do Phase 0 only. Stop when its acceptance checks pass and show me the results.
4. For each next phase, say: `Do Phase N from PLAN.md. Stop when its acceptance checks pass.`
5. Commit after every phase (`git commit -m "Phase N: ..."`). If a phase goes wrong, `git reset --hard` and retry with more specific instructions.

One phase per session keeps Claude Code focused. Use `/clear` between phases; CLAUDE.md and PLAN.md carry the context.

---

## Project rules (copy into CLAUDE.md)

```markdown
# DocSense

RAG question answering over PDFs with citations. Monorepo: `backend/` (FastAPI, Python 3.11) and `frontend/` (Next.js, TypeScript).
The full plan is in PLAN.md. Only work on the phase I ask for.

## Rules
- Write retrieval logic in plain Python (no LangChain/LlamaIndex chains). Small libraries are fine.
- Every LLM call goes through `backend/app/llm/` so the provider can be swapped by config.
- All config through environment variables, read in `backend/app/config.py` (pydantic-settings). Never hard-code keys. Keep `.env.example` updated.
- Type hints everywhere; `ruff` and `mypy` must pass for backend, `eslint` and `tsc --noEmit` for frontend.
- Every new backend module gets pytest tests. Mock the LLM in unit tests.
- Frontend: Tailwind + shadcn/ui only, no other component libraries. Follow the UI spec in PLAN.md.
- Keep functions small. No dead code, no commented-out code.
- After each phase, update README.md's "Status" section.

## Commands
- Backend: `cd backend && uv run uvicorn app.main:app --reload`
- Backend tests: `cd backend && uv run pytest`
- Frontend: `cd frontend && pnpm dev`
- Everything: `docker compose up --build`
- Eval: `cd backend && uv run python -m eval.run --config configs/hybrid_rerank.yaml`
```

---

## Architecture

```
frontend (Next.js)  ──HTTP/SSE──▶  backend (FastAPI)
                                     ├── ingest:   parse → chunk → embed → Qdrant + BM25 index
                                     ├── query:    rewrite → hybrid search → rerank → LLM → citations
                                     ├── eval:     test set → metrics → results stored in SQLite
                                     └── storage:  Qdrant (vectors), SQLite (docs, chats, eval runs), local disk (PDF files)
```

## Tech stack

| Layer | Choice |
| --- | --- |
| Backend | Python 3.11, FastAPI, uv for packages, pydantic-settings |
| PDF parsing | PyMuPDF (text + page numbers), pdfplumber (tables), pytesseract for scanned pages |
| Embeddings | `BAAI/bge-small-en-v1.5` via sentence-transformers (CPU is fine) |
| Vector DB | Qdrant (Docker locally, Qdrant Cloud free tier when deployed) |
| Keyword search | `rank-bm25`, index pickled to disk per collection |
| Reranker | `BAAI/bge-reranker-base` cross-encoder |
| LLM | Provider interface with two adapters: OpenAI-compatible (works with Groq, Gemini, OpenAI, Ollama) and Anthropic. Default: whichever free tier you have a key for |
| Metadata DB | SQLite via SQLModel |
| Eval | Own metrics code + Ragas for faithfulness (optional) |
| Frontend | Next.js 15 (App Router), TypeScript, Tailwind, shadcn/ui, lucide-react icons, react-pdf for the viewer, Recharts for eval charts, TanStack Query |
| Ops | Docker Compose, GitHub Actions, pytest, ruff, mypy |
| Deploy | Backend on Render or Hugging Face Spaces (Docker), frontend on Vercel, vectors on Qdrant Cloud |

## Repo layout

```
docsense/
├── PLAN.md  CLAUDE.md  README.md  docker-compose.yml  .env.example
├── .github/workflows/ci.yml
├── backend/
│   ├── pyproject.toml  Dockerfile
│   ├── app/
│   │   ├── main.py  config.py  db.py  models.py
│   │   ├── api/        documents.py  chat.py  eval.py  health.py
│   │   ├── ingest/     parser.py  chunker.py  embedder.py  indexer.py
│   │   ├── retrieval/  vector.py  bm25.py  hybrid.py  reranker.py  rewrite.py
│   │   ├── llm/        base.py  openai_compat.py  anthropic.py  prompts.py
│   │   └── answer/     generator.py  citations.py  guardrails.py
│   ├── eval/           run.py  metrics.py  testset.py  configs/
│   ├── data/           samples/ (preloaded PDFs)  testset.jsonl
│   └── tests/
└── frontend/
    ├── package.json  Dockerfile
    └── src/
        ├── app/        layout.tsx  page.tsx (chat)  documents/page.tsx  eval/page.tsx
        ├── components/ chat/  documents/  sources/  eval/  ui/ (shadcn)
        └── lib/        api.ts  types.ts  sse.ts
```

## API contract

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Liveness, Qdrant and LLM reachability |
| POST | `/documents` | Upload one or more PDFs (multipart). Returns document ids; ingestion runs as a background task |
| GET | `/documents` | List documents with status (`queued`, `processing`, `ready`, `failed`), page count, chunk count |
| GET | `/documents/{id}/file` | Serve the PDF for the viewer |
| DELETE | `/documents/{id}` | Remove the document, its chunks and vectors |
| POST | `/chat` | Body: `{conversation_id?, question, document_ids?}`. Streams Server-Sent Events: `token`, `sources`, `done` (with latency, tokens, cost) |
| GET | `/conversations` / `/conversations/{id}` | Chat history |
| POST | `/feedback` | Thumbs up/down on a message |
| POST | `/eval/runs` | Start an eval run with a named config |
| GET | `/eval/runs` / `/eval/runs/{id}` | Run summaries and per-question results |

Source object returned with each answer:
```json
{"n": 1, "document_id": "…", "document_name": "rbi_circular_2024.pdf", "page": 7, "snippet": "…", "score": 0.83}
```
The answer text marks citations as `[1]`, `[2]`, matching `n`.

---

## UI spec

**Look and feel.** Clean, calm, document-focused, in the spirit of Linear or Perplexity. Neutral zinc palette, one accent colour (indigo-600), Inter font, 14px base text, generous whitespace, rounded-xl cards, subtle borders instead of shadows. Full dark mode via a toggle in the header (next-themes). Responsive: three panes on desktop, tabs on mobile.

**Layout (desktop, ≥1280px):**

```
┌───────────────────────────────────────────────────────────────────────┐
│ ◆ DocSense        Chat · Documents · Evaluation             ☾  GitHub │
├──────────────┬───────────────────────────────────┬────────────────────┤
│ Conversations│                                   │  Sources           │
│ + New chat   │   Message list                    │  ┌──────────────┐  │
│              │   (user right, assistant left,    │  │ [1] doc p.7  │  │
│ Today        │    answer streams in, [1] [2]     │  │ snippet…     │  │
│  · Repo rate │    chips are clickable)           │  └──────────────┘  │
│  · KYC rules │                                   │  PDF viewer opens  │
│              │                                   │  at the cited page │
│ Documents ▾  │                                   │  with the snippet  │
│ ☑ circular1  │ ┌───────────────────────────────┐ │  highlighted       │
│ ☑ circular2  │ │ Ask about your documents…  ➤  │ │                    │
│              │ └───────────────────────────────┘ │                    │
│              │  Searching 2 docs · ~1.8s · ₹0.02 │                    │
└──────────────┴───────────────────────────────────┴────────────────────┘
   260px              flexible                         420px, collapsible
```

**Screens and components:**

1. **Chat page (`/`)**
   - Empty state: logo, one-line pitch, 4 suggested questions as clickable cards built from the sample docs, and an "Upload your own PDF" button.
   - Messages: Markdown rendering, citation chips `[1]` styled as small indigo pills; hover shows a tooltip with doc name and page; click opens the source in the right pane.
   - While answering: a step indicator ("Rewriting query → Searching → Reranking → Writing answer") driven by SSE events, then tokens stream in.
   - Under each answer: copy button, thumbs up/down, and a muted line "5 sources · 1.6s · 1,240 tokens".
   - "I don't know" answers render in an amber callout: "The selected documents don't cover this."
   - Input: auto-growing textarea, Enter to send, Shift+Enter for newline, a document-scope dropdown ("All documents" or a chosen subset).
2. **Sources pane**
   - List of source cards (doc name, page, relevance bar, snippet with matched words bolded).
   - Clicking a card opens react-pdf at that page with the snippet's text highlighted. Zoom and page controls. Collapsible.
3. **Documents page (`/documents`)**
   - Drag-and-drop upload zone (multiple PDFs, 20 MB limit each, shows per-file progress).
   - Table: name, pages, chunks, status badge (queued grey, processing blue with spinner, ready green, failed red with reason), uploaded date, delete with confirm dialog.
   - Status polls every 2 seconds while anything is processing.
4. **Evaluation page (`/eval`)**
   - Top row: stat cards for the latest run (Hit rate @5, MRR, Faithfulness, Answer correctness, Refusal accuracy, p95 latency) with change vs previous run.
   - Grouped bar chart comparing configs (vector-only, hybrid, hybrid + rerank).
   - Table of runs (config, date, metrics); click a run to see per-question results with pass/fail filters and the retrieved pages vs the expected page.
   - "Run evaluation" button with config picker (disabled on the public demo).
5. **Global**
   - Toasts for errors (sonner). Skeleton loaders, never blank screens. Keyboard shortcut `Ctrl+K` for new chat. Accessible: focus rings, aria labels, colour contrast AA.

---

## Phases

Each phase lists what to build and the acceptance checks Claude Code must run before stopping.

### Phase 0: Scaffold (½ day)
- Create the repo layout above, `pyproject.toml` with uv, Next.js app with Tailwind and shadcn/ui initialised (button, card, input, textarea, badge, dialog, dropdown-menu, tooltip, tabs, table, skeleton, sonner).
- `docker-compose.yml` with qdrant, backend, frontend. `.env.example` with every variable.
- FastAPI `/health`, a Next.js page that calls it and shows "Backend: OK".
- Ruff, mypy, eslint configs; GitHub Actions running lint + tests for both apps.

**Acceptance:** `docker compose up --build` starts all three; the frontend shows Backend OK; `pytest`, `ruff`, `mypy`, `pnpm lint`, `pnpm tsc --noEmit` all pass.

### Phase 1: Ingestion pipeline (1–2 days)
- `parser.py`: PyMuPDF text per page; pdfplumber tables converted to Markdown tables; if a page has under 50 characters of text, OCR it with Tesseract.
- `chunker.py`: token-based chunks (default 512, overlap 64, configurable), never crossing page boundaries; each chunk keeps `document_id, page, chunk_index, text`.
- `embedder.py`: bge-small, batch embedding, normalised vectors; model loaded once.
- `indexer.py`: upsert to Qdrant with payload; build and save BM25 index; update SQLite document status.
- `POST/GET/DELETE /documents` and `/documents/{id}/file`, ingestion as a FastAPI background task.
- Put 5–10 sample PDFs in `backend/data/samples/` and a script `python -m app.ingest.load_samples`.

**Acceptance:** tests for chunker (boundaries, overlap, page metadata) and parser (fixture PDF incl. one scanned page); uploading a sample through the API reaches `ready` with correct page and chunk counts.

### Phase 2: Retrieval and answers (2 days)
- `vector.py`, `bm25.py`, `hybrid.py` (Reciprocal Rank Fusion, k=60), `reranker.py` (top 20 in, top 5 out). Retrieval mode is a config value: `vector`, `hybrid`, `hybrid_rerank`.
- `rewrite.py`: uses the LLM to turn a follow-up into a standalone question using the last 4 turns.
- `llm/`: `LLMClient` protocol with `stream(messages) -> AsyncIterator[str]` and token counting; OpenAI-compatible and Anthropic adapters selected by `LLM_PROVIDER`.
- `prompts.py`: system prompt that requires answering only from the numbered sources, citing `[n]` after each claim, and replying with a fixed "not covered" message if the sources don't contain the answer.
- `guardrails.py`: if the top reranker score is below a threshold, skip the LLM and return the not-covered answer; strip instructions found inside document text (basic prompt-injection defence).
- `citations.py`: parse `[n]` from the answer, drop citations that point to sources not given.
- `POST /chat` streaming SSE with events `status`, `token`, `sources`, `done`; save conversations and messages in SQLite; `/feedback`.

**Acceptance:** unit tests for RRF, citation parsing and the guardrail (LLM mocked); a manual `curl -N` to `/chat` streams a cited answer about a sample doc and a not-covered answer for an unrelated question.

### Phase 3: Frontend (2–3 days)
- Build every screen in the UI spec except the Evaluation page.
- `lib/sse.ts` for streaming with `fetch` + ReadableStream; TanStack Query for lists.
- Source pane with react-pdf, opening at the cited page and highlighting the snippet.
- Dark mode, mobile tabs layout, empty states, skeletons, toasts.

**Acceptance:** `pnpm build` passes with no type errors; run the app and walk through: upload a PDF, watch status go to ready, ask a question, see streaming text, click `[1]` and land on the right page with highlight, toggle dark mode, check a 390px-wide mobile view. Take screenshots of each into `docs/screenshots/`.

### Phase 4: Evaluation (2 days)
- `data/testset.jsonl`: fields `id, question, answer, document, page, answerable`. Script `eval/testset.py` drafts questions with the LLM from random chunks into `testset_draft.jsonl` for human review (you then hand-check and fix them; target 120 including ~20 unanswerable).
- `metrics.py`: hit rate @k, MRR, refusal accuracy, latency p50/p95, cost; answer correctness and faithfulness via an LLM judge with a fixed rubric prompt (Ragas optional).
- `run.py`: runs a YAML config (`chunk_size`, `retrieval_mode`, `top_k`, `embedding_model`, `llm`) over the test set, stores the run and per-question results in SQLite, prints a Markdown table.
- Configs: `vector.yaml`, `hybrid.yaml`, `hybrid_rerank.yaml`, plus chunk-size variants.
- `/eval/runs` endpoints and the Evaluation page from the UI spec.
- CI: run retrieval-only metrics (no LLM cost) on a 30-question subset; fail if hit rate @5 drops more than 3 points below the value in `eval/baseline.json`.

**Acceptance:** all configs run end to end; the Evaluation page shows the comparison chart; the CI gate fails when you deliberately break retrieval.

### Phase 5: Production polish (1–2 days)
- Per-IP rate limit on `/chat` (slowapi), upload size and type checks, request IDs and structured JSON logs.
- Cache embeddings of repeated queries; warm-load models at startup.
- `DEMO_MODE=true` disables uploads beyond the samples and the Run evaluation button.
- Multi-stage Dockerfiles; backend image runs as non-root.
- Deploy: backend to Render or Hugging Face Spaces, frontend to Vercel, vectors to Qdrant Cloud. Document the steps in README.

**Acceptance:** the deployed demo answers a sample question with citations; rate limit returns 429 after the limit; Lighthouse score ≥ 90 for performance and accessibility on the chat page.

### Phase 6: README and showcase (½ day)
- README: one-line pitch, live demo link, demo GIF, results table from Phase 4, architecture diagram, design decisions, what failed and what you changed, how to run locally, limitations.
- Fill in the resume bullets from the plan doc with your real numbers.

**Acceptance:** a stranger can clone, add a key to `.env`, run `docker compose up`, and ask a question within 10 minutes.

---

## Prompting tips for Claude Code

- Start each phase with "Plan first": ask Claude Code to propose the file changes before writing code (or use plan mode with Shift+Tab), then approve.
- When something looks off in the UI, paste a screenshot and describe exactly what you want changed.
- Ask it to run the acceptance checks itself and paste the output; don't accept "should work".
- Read every file it writes for Phases 1, 2 and 4. You will be asked about this code in interviews.
- If a phase takes more than ~3 back-and-forths on the same bug, `/clear`, then describe the bug fresh with the error output.

## Environment variables (`.env.example`)

```
LLM_PROVIDER=openai_compat        # or anthropic
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=
LLM_MODEL=
JUDGE_MODEL=
EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
RERANKER_MODEL=BAAI/bge-reranker-base
QDRANT_URL=http://qdrant:6333
QDRANT_API_KEY=
RETRIEVAL_MODE=hybrid_rerank
CHUNK_SIZE=512
CHUNK_OVERLAP=64
TOP_K=5
RERANK_MIN_SCORE=0.2
DEMO_MODE=false
RATE_LIMIT=20/minute
NEXT_PUBLIC_API_URL=http://localhost:8000
```

Check the current model names and free-tier limits on your LLM provider's site before you fill these in.
