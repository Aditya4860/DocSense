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

## Evaluation

Quality is measured, not assumed. `backend/data/testset.jsonl` holds 119 questions over the six
sample PDFs: 98 with the page that answers them and 21 the documents don't cover (about half
near-domain, such as vendor certifications or other laws, and half everyday questions). They
were drafted by an LLM from random chunks (`python -m eval.testset`), then hand-checked:
questions whose answer appears on several pages, or that named the wrong document, were
dropped or reworded.

Each config in `backend/eval/configs/` is run over the whole set with the same retrieval,
guardrail, prompt and citation code the chat uses:

| Metric | How it is measured |
|---|---|
| Hit rate @5 | the expected page is among the 5 retrieved chunks |
| MRR | 1 / rank of the first chunk from the expected page |
| Answer correctness | LLM judge with a fixed 0/1/2 rubric against the reference answer; declining an answerable question scores 0 |
| Faithfulness | LLM judge: is every claim backed by the retrieved sources |
| Refusal accuracy | answered when covered, declined when not |
| p50 / p95 latency | question to finished answer (retrieval alone in retrieval-only runs) |

Results on the 119 questions (hit rate and MRR over the 98 answerable ones):

| Config | Hit rate @5 | MRR | Refusal accuracy | Correctness | Faithfulness | p50 / p95 latency |
|---|---|---|---|---|---|---|
| Vector | 65.3% | 0.50 | 82.4% | 72.4% | 100% | 3.2 s / 7.9 s |
| Hybrid (vector + BM25, RRF) | 83.7% | 0.64 | | | | 25 ms / 33 ms |
| Hybrid + rerank | **94.9%** | **0.83** | 90.8% | | | 7.5 s / 8.5 s |
| Hybrid + rerank, 10 candidates | 91.8% | 0.80 | 90.8% | | | 4.3 s / 4.7 s |
| Hybrid + rerank, 256-token chunks | 93.9% | 0.81 | 90.8% | | | 5.5 s / 7.0 s |
| Hybrid + rerank, 128-token chunks | 86.7% | 0.77 | 93.3% | | | 2.9 s / 3.6 s |

The vector row is a full run: gemini-3.5-flash-lite answers and judges, and latency is question
to finished answer. The other rows are retrieval-only runs: no judge scores, refusals come from
the reranker guardrail alone, and latency is retrieval alone (on a laptop CPU). LLM-judged runs
of the hybrid configs are pending; the free-tier daily quota ran out.

What the numbers say:
- Keyword search matters on standards text full of identifiers ("MS-2.5-001", "PO.5.2"): adding
  BM25 lifts hit rate by 18 points.
- The cross-encoder reranker is the largest single gain (+11 points, MRR 0.64 to 0.83), and the
  most expensive step: scoring 20 passages of 512 tokens takes ~7 s on this CPU.
- Two ways to make reranking cheaper: score fewer candidates (10 instead of 20: 3 points of hit
  rate for 43% less latency) or smaller chunks, which split answers across chunks (256 tokens:
  1 point for 28% less latency; 128 tokens: 8 points). Dynamic int8 quantization of the reranker
  was tried and dropped: 14% faster on this CPU, and it reordered the top results.
- Most wrong answers are declines, not inventions: 21 of the vector config's 24 incorrect answers
  are "not covered" replies after retrieval missed the page. Faithfulness at 100% says the model
  stays within its sources, but the judge is the same small model, so read it as an upper bound.

```bash
cd backend
uv run python -m eval.run --config configs/hybrid_rerank.yaml   # one config; prints the table
uv run python -m eval.run --config hybrid --retrieval-only      # no LLM, no cost
uv run python -m eval.gate                                      # the CI check below
```

Runs are stored in SQLite and shown on the Evaluation page (`/eval`), which can also start
them. With embedded Qdrant, stop the API before running the CLI. On a free tier, set
`EVAL_REQUEST_INTERVAL` (seconds between LLM calls) and `EVAL_CONCURRENCY`.

CI runs a retrieval-only gate on an evenly spaced 30-question subset and fails if hit rate @5
drops more than 3 points below `backend/eval/baseline.json` (`python -m eval.gate --update`
records a new baseline).

## Deploy

The public demo runs the backend on a Hugging Face Space (free CPU: 2 vCPU, 16 GB RAM, enough for
the reranker), vectors on Qdrant Cloud (free 1 GB cluster) and the frontend on Vercel. Render's
free tier (512 MB) is too small for the reranker.

1. **Qdrant Cloud**: create a free cluster and an API key. Note the cluster URL.
2. **Backend (Hugging Face Space)**: create a Space with the Docker SDK (blank template). In its
   `README.md` front matter add `app_port: 8000`. Under *Settings*, add:
   - secrets: `LLM_API_KEY`, `QDRANT_API_KEY`
   - variables: `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_MODEL`, `QDRANT_URL`, `DEMO_MODE=true`,
     `LOAD_SAMPLES_ON_STARTUP=true`, `FORWARDED_ALLOW_IPS=*`, `RERANK_POOL=10`,
     `CORS_ORIGINS=["https://<your-app>.vercel.app"]`

   Then push the backend folder:
   ```bash
   pip install -U huggingface_hub && hf auth login
   hf upload <user>/<space> backend . --repo-type space \
     --exclude ".venv/*" --exclude "storage/*" --exclude "tests/*" --exclude "**/__pycache__/*"
   ```
   The image has the models baked in; the first start ingests the sample PDFs (a few minutes;
   the Documents page shows progress). The Space's disk is not persistent, so SQLite and the
   keyword index are rebuilt from the samples on every restart; sample ids are stable, so the
   vectors in Qdrant Cloud are overwritten, not duplicated.
3. **Frontend (Vercel)**: import the repository, set the root directory to `frontend`, and set
   `NEXT_PUBLIC_API_URL=https://<user>-<space>.hf.space` (and optionally `NEXT_PUBLIC_GITHUB_URL`).

`FORWARDED_ALLOW_IPS=*` makes the per-IP rate limit use the client address from the platform
proxy's `X-Forwarded-For`; without it every visitor shares the proxy's address and one limit.
`RERANK_POOL=10` halves reranking time on the Space's 2 vCPUs for about 3 points of hit rate
(see the results above).

Every response carries an `X-Request-ID` (the caller's, if it sends a well-formed one), and the
backend logs one JSON object per line, each with the request id, so a slow or failed answer can
be traced from the browser's network panel to the server log.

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
- Phase 4 (evaluation): done. A hand-checked 119-question test set, hit rate @5, MRR, refusal
  accuracy, latency, cost and an LLM judge (correctness, faithfulness) with a fixed rubric; five
  YAML configs run from the CLI or the Evaluation page (stat cards with change vs the previous
  run, a comparison chart, run history and per-question results); a CI gate fails the build when
  retrieval hit rate drops more than 3 points.
- Phase 5 (production polish): built, deployment pending. Per-IP rate limit on questions (429
  with Retry-After), upload type and size checks, request ids and JSON logs, cached query
  embeddings, models loaded at startup, interrupted ingestion resumed, `DEMO_MODE`, models baked
  into the backend image, deploy steps above. Lighthouse on the chat page: mobile 94-97
  performance and 100 accessibility, desktop 100 and 100.
