# DocSense

Ask questions about your PDFs and get answers that cite the exact page, with retrieval and
answer quality measured on a 119-question test set instead of assumed.

**Live demo:** not deployed yet; the steps are under [Deploy](#deploy).

![Asking a question: the answer streams in with citation chips, and a chip opens the PDF at the cited page](docs/demo.gif)

- **Cited answers.** Each claim carries a `[n]` marker; clicking it opens the PDF at that page
  with the passage highlighted. Questions the documents don't cover are declined instead of
  answered from the model's memory.
- **Hybrid retrieval.** Dense vectors and BM25 keywords fused with reciprocal rank fusion, then a
  cross-encoder reranker: 94.9% of questions find the answering page in the top 5, against
  65.3% for vector search alone.
- **Evaluation dashboard.** Hit rate, MRR, refusal accuracy, LLM-judged correctness and
  faithfulness, latency and cost per config, with run history and the failing questions. A CI
  gate fails the build if retrieval quality drops.
- **Any LLM.** OpenAI-compatible APIs (Gemini, Groq, OpenAI, Ollama) or Anthropic, chosen in `.env`.

| Chat | Evaluation | Mobile |
|---|---|---|
| ![Streamed answer](docs/screenshots/chat-answer.png) | ![Evaluation dashboard](docs/screenshots/eval-light.png) | ![Mobile sources](docs/screenshots/mobile-sources.png) |

## Run it locally

You need Docker and an LLM API key. A free [Google AI Studio](https://aistudio.google.com/apikey)
key works; so do Groq, OpenAI, a local Ollama, or Anthropic.

```bash
git clone https://github.com/Aditya4860/DocSense.git && cd DocSense
cp .env.example .env
```

Set three lines in `.env` (Gemini shown; `.env.example` has the other providers):

```bash
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_API_KEY=<your key>
LLM_MODEL=gemini-3.5-flash-lite
```

```bash
docker compose up --build   # then open http://localhost:3000
```

The first build downloads the embedding and reranker models into the image (about 1.2 GB). On
first start the backend ingests the six sample PDFs (NIST AI and cybersecurity standards, 357
pages; about 3 minutes on a laptop CPU). The Documents page shows their progress, and the chat
suggests questions once they are ready. Upload your own PDFs on the Documents page.

Without Docker (Python 3.11 with [uv](https://docs.astral.sh/uv/), Node 22 with pnpm), with
`QDRANT_URL` left empty as in `.env.example`, Qdrant runs embedded under `backend/storage/qdrant`:

```bash
cd backend
uv sync && uv run python -m app.ingest.load_samples   # ingest the samples once
uv run uvicorn app.main:app --reload                  # API on :8000

cd frontend                                           # in a second terminal
pnpm install && pnpm dev                              # UI on :3000
```

OCR of scanned pages needs [Tesseract](https://github.com/tesseract-ocr/tesseract) on the PATH
(the Docker image has it); without it, text pages work and image-only pages stay empty.

Checks: `cd backend && uv run pytest && uv run ruff check . && uv run mypy`, and
`cd frontend && pnpm lint && pnpm tsc --noEmit && pnpm build`.

## Architecture

```mermaid
flowchart TB
    Docs["Documents page"] -- upload --> Parse
    subgraph Ingest["Ingestion (background thread)"]
        direction LR
        Parse["Parse: PyMuPDF text,<br/>pdfplumber tables,<br/>Tesseract OCR"] --> Split["Chunk: 512 tokens,<br/>never across pages"] --> Embed["Embed:<br/>bge-small-en-v1.5"]
    end
    subgraph Stores["Storage"]
        direction LR
        Files[("PDF files")]
        SQLite[("SQLite: documents, chunks,<br/>chats, eval runs")]
        BM25[("BM25 index")]
        Qdrant[("Qdrant vectors")]
    end
    Parse --> Files
    Split --> SQLite
    Split --> BM25
    Embed --> Qdrant
    Chat["Chat page"] -- "question (SSE stream back)" --> Rewrite
    Eval["Evaluation page"] -- start run --> Runner["Eval runner + LLM judge"] -- each test question --> Rewrite
    subgraph Answer["Question to answer"]
        direction LR
        Rewrite["Rewrite<br/>follow-up"] --> Search["Dense + BM25,<br/>RRF fusion"] --> Rerank["Rerank top 20:<br/>bge-reranker-base"] --> Guard{"Best score<br/>≥ 0.2?"}
        Guard -- yes --> LLM["LLM adapter:<br/>OpenAI-compatible<br/>or Anthropic"] --> Cite["Check<br/>citations"]
        Guard -- no --> Decline["Decline,<br/>no LLM call"]
    end
    BM25 --> Search
    Qdrant --> Search
```

The eval runner calls the same retrieval, guardrail, prompt and citation code as the chat, so
its numbers describe what users get. Every LLM call goes through one provider interface in
`backend/app/llm/`; retrieval is plain Python (no LangChain or LlamaIndex).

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

## Design decisions

- **Chunks never cross a page boundary.** A citation then names one page, and the viewer can
  open it and highlight the passage. 512-token chunks with 64 overlap won on the test set:
  256 tokens lost 1 point of hit rate, 128 tokens lost 8.
- **Hybrid search before a reranker.** Standards text is full of identifiers that embeddings
  blur ("PO.5.2", "MS-2.5-001"); BM25 matches them exactly. Reciprocal rank fusion merges the two
  lists without tuning score scales, and the cross-encoder reads question and passage together
  to order the top 20.
- **Decline before calling the LLM.** If the best reranker score is under 0.2, the answer is a
  polite "not covered" with no LLM call: no cost, no LLM latency, nothing to hallucinate from. The
  threshold gets 90.8% refusal accuracy on retrieval alone.
- **Citations are checked, sources are sanitized.** Markers that point at a source the model was
  not given are removed, and sentences in retrieved text that read like instructions to the model
  ("ignore previous instructions") are replaced with a marker before the prompt is built.
- **Plain Python retrieval, one LLM interface.** Each step is a small function that can be read,
  tested and measured on its own; the provider is a config line, which is how the evaluation ran
  on Gemini's free tier.
- **Evaluation is part of the product.** Configs are YAML, runs are stored in SQLite with every
  per-question result, and a retrieval-only check (no LLM, no cost, deterministic) runs in CI.
- **Sample documents.** Six public-domain NIST standards: long, structured, table-heavy and full
  of identifiers, which is what makes retrieval hard. Replace `backend/data/samples/` to change
  the domain.

## What failed and what changed

- **Vector search alone found the right page for only 65% of questions.** Embeddings blur the
  difference between near-identical identifiers and section names. Adding BM25 with RRF took it
  to 84%, and the reranker to 95%.
- **rank-bm25 ignored common terms.** Its Okapi IDF gives next to no weight to any term found in
  half the chunks or more, which hurts most when a search is scoped to one document, where a
  question's key terms appear in many chunks. Switched to Lucene's IDF, which stays positive.
- **pdfplumber found tables that weren't tables.** Boxed text and page frames came out as tables
  whose cells missed most of the text inside them, so that text was lost. A detected table is now kept only if its cells hold 80%
  of the words inside its box.
- **Reranking takes ~7 s on a laptop CPU.** Dynamic int8 quantization was 14% faster but changed
  the order of the top results, so it was dropped. Scoring 10 candidates instead of 20 is 43%
  faster for 3 points of hit rate; it is a setting (`RERANK_POOL`) and the deploy uses it.
- **A stalled LLM provider held the answer stream for 3 minutes** (60 s timeout, 3 attempts).
  Now 30 s and one retry, both configurable, then a clear error in the chat.
- **The LLM-drafted test set had mistakes.** Some questions had answers on several pages, or
  named the wrong document; they were reworded or dropped by hand before any run counted.
- **Free-tier rate limits broke evaluation runs.** Added pacing between LLM calls, concurrent
  questions with retrieval kept sequential (so latency stays comparable), and retrieval-only
  runs that need no LLM.
- **The CI gate's own runs filled the dashboard.** The gate now deletes its run after measuring.
- **Mobile Lighthouse performance was 81-91.** Reading the conversation id on the server let the
  chat page prerender, and the Markdown renderer loads lazily: now 94-97, and accessibility 100
  after replacing tabs that had no tab panels with a segmented control.

## Limitations

- English only: the embedding and reranker models are English models.
- Reranking on CPU dominates latency (4-9 s per question before the LLM starts). A GPU, or a
  smaller reranker, would bring it under a second.
- The LLM judge is the same small model that answers, so the faithfulness score is likely
  lenient; LLM-judged runs of the hybrid configs are still to come (free-tier quota).
- Test-set labels were re-checked for retrieval misses only, so hit rate may be slightly high.
- One backend process: uploads are ingested in a background thread, not a job queue, and the rate
  limit is counted in memory. Embedded Qdrant (local dev) allows one process at a time.
- No accounts: anyone who can reach the app can upload and delete. `DEMO_MODE=true` limits a
  public deployment to the sample documents.
- Answers cite pages, not exact lines; the viewer highlights the cited passage within the page.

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
- Phase 6 (README): written; checks pending. Pitch, architecture diagram, design decisions, what
  failed and what changed, limitations, run-locally steps. A fresh clone passes all tests and
  builds and ingests the samples in 3 minutes without Docker. Still to do: the live demo link,
  a demo GIF, and a timed `docker compose up` from a clean machine.
