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
- Phase 1 (ingestion): done. PyMuPDF text, pdfplumber tables as Markdown (misdetected boxes are
  rejected), Tesseract OCR for pages under 50 characters, token chunks (512/64) that never cross
  pages, bge-small embeddings into Qdrant, a BM25 index (Lucene IDF) on disk, and
  `POST/GET/DELETE /documents` with background ingestion. Six NIST sample PDFs load with
  `uv run python -m app.ingest.load_samples`.
- Phase 2 (retrieval and answers): done. Dense + BM25 search fused with RRF, bge-reranker-base
  reranking, follow-up rewriting, a refusal guardrail and prompt-injection sanitizing, citation
  checking, OpenAI-compatible (Groq, Gemini, OpenAI, Ollama) and Anthropic adapters, streaming
  `POST /chat` (SSE), conversation history and answer feedback.
- Phase 3 (frontend): done. Chat with streamed answers, a step indicator and citation chips; a
  sources pane whose cards open the PDF at the cited page with the snippet highlighted; chat
  history, document scope, feedback and copy; a documents page with drag-and-drop upload,
  live status and delete; dark mode and a tabbed mobile layout. Screenshots in
  `docs/screenshots/`.
