# Progress

Resume point for the build. See PLAN.md for the phase specs and CLAUDE.md for rules and commands.

## Phases
- [x] Phase 0: Scaffold (checks: pytest, ruff, mypy, eslint, tsc, build, browser shows Backend OK; `docker compose up` not run, Docker is not installed on this machine)
- [x] Phase 1: Ingestion pipeline (unit tests for chunker/parser/BM25/indexer/API; real upload of nist_csf_2_0.pdf reached ready with 32 pages = PyMuPDF and 45 chunks = SQLite = Qdrant = BM25; real-Tesseract test skips locally: Tesseract not installed)
- [x] Phase 2: Retrieval and answers (84 tests, LLM mocked; real `curl -N /chat` with Gemini
  gemini-3.5-flash-lite: cited answer from SP 800-63B p.25, follow-up rewritten, unrelated
  question refused without an LLM call)
- [x] Phase 3: Frontend (lint, tsc, build pass; Edge walkthrough: upload went Processing to Ready,
  answer streamed with steps, citation opened SP 800-63B p.25 with 11 highlighted spans, dark mode,
  390px mobile with no horizontal overflow; 14 screenshots in docs/screenshots/)
- [x] Phase 4: Evaluation (all five configs ran end to end over 119 questions: `vector` with
  gemini-3.5-flash-lite answering and judging, the other four retrieval-only because the
  free-tier daily quota ran out; Evaluation page screenshots in docs/screenshots/eval-*.png; gate
  baseline 92.0% on 30 questions, passes at 92.0%, exits 1 at 4.0% with the reranker sort reversed)
- [ ] Phase 5: Production polish (all built and checked locally except the deployment itself:
  429 after RATE_LIMIT verified live; demo mode blocks upload/delete (403) and hides them in the
  UI; X-Request-ID echoed and JSON access lines logged; Lighthouse chat page mobile 94-97 perf /
  100 a11y over three runs, desktop 100/100. Not done: deploy (needs the user's Hugging Face,
  Qdrant Cloud and Vercel accounts and a GitHub repo); Docker images not built locally (no
  Docker here), CI builds them once the repo is on GitHub)
- [ ] Phase 6: README and showcase (README written: pitch, screenshots, run-locally steps,
  Mermaid architecture diagram (rendered and checked), design decisions, what failed and what
  changed, limitations; resume bullets in docs/resume-bullets.md. Fresh clone: 159 tests pass,
  frontend lint/tsc/build pass, samples ingest in 175 s, no-key chat shows "No LLM is
  configured". Not done: live demo link (deploy), demo GIF (needs LLM quota), timed
  `docker compose up` from a clean machine (no Docker here))

## Environment notes
- Windows dev machine, no Docker installed: run Qdrant embedded (`QDRANT_URL` empty) for local checks.
- `uv` lives in `%APPDATA%\Python\Python314\Scripts` (added to the user PATH).
- Network is slow (~50–300 KB/s per connection); model and wheel downloads take a while.

## Decisions
- Sample domain: six NIST AI/cybersecurity standards (public domain). The plan implied RBI circulars,
  but rbi.org.in / rbidocs.rbi.org.in block this machine. Swappable: replace backend/data/samples.

## Next up
Deployment decided (2026-12-21): backend on Render free (user cannot use paid plans; Hugging Face
Docker Spaces now need PRO), frontend on Vercel, no Qdrant Cloud, no Supabase. Models moved from
sentence-transformers/PyTorch to fastembed/ONNX (identical eval numbers). `render.yaml` builds the
image with BAKE_SAMPLES=true, BAKE_RERANKER=false and runs RETRIEVAL_MODE=hybrid. The CI job
`render-image` checks that image within 0.1 CPU / 512 MB. Refresh the demo's dashboard data with
`uv run python -m eval.snapshot export data/eval_snapshot.json`.

All remaining items need something from the user:
1. Deploy (Phase 5 acceptance, Phase 6 demo link): the user signs in to Render and Vercel with
   GitHub and follows README "Deploy" (Render asks for LLM_API_KEY and CORS_ORIGINS).
2. Docker on this machine (or CI on GitHub) for the `docker compose up` stranger check.
3. Gemini quota (resets midnight Pacific) or a paid key: LLM-judged `hybrid` and
   `hybrid_rerank` runs, then the README table, eval screenshots, the [bracketed] resume
   bullets, and a demo GIF (record the chat answering a sample question with Playwright).

Phase 5 notes:
- Reranker speed: dynamic int8 quantization tried and dropped (14% faster, reordered results).
  RERANK_POOL=10 measured instead: 91.8% hit rate at 4.3 s p50 vs 94.9% at 7.5 s; stored as the
  `hybrid_rerank_pool10` config. Default stays 20; deploy docs suggest 10 on 2 vCPUs.
- The chat page reads `?c=` from server `searchParams` (not useSearchParams) so it prerenders;
  that and lazy-loading the Markdown renderer took mobile Lighthouse from 81-91 to 94-97.

Still owed from Phase 4, after the Gemini quota resets (midnight Pacific; 500 requests/day for
gemini-3.5-flash-lite, 20/day for gemini-3-flash-preview): LLM-judged runs of `hybrid` and
`hybrid_rerank` (~200 calls each), then refresh the README results table and the eval
screenshots. With the API running: `POST /eval/runs {"config": "hybrid"}`; or stop the API and
`uv run python -m eval.run --config hybrid` (EVAL_REQUEST_INTERVAL=4, EVAL_CONCURRENCY=3 in .env).

Phase 4 caveats worth keeping in mind:
- Only retrieval misses were audited for label errors (two dropped: answers on several pages);
  hits were not re-checked, so hit rate may be slightly optimistic.
- The judge is the answering model (flash-lite); faithfulness was 100% on `vector`, likely lenient.
- A partial `hybrid` LLM run (72 of 119 before the quota ran out, since deleted) scored hit rate
  0.819 and correctness 0.889 on those questions.

Screenshot walkthrough scripts (playwright-core driving the system Edge) lived in the session
scratchpad; re-create them if screenshots need refreshing.

LLM setup in the user's `.env` (since 2026-12-21): Groq, LLM_MODEL=openai/gpt-oss-120b, LLM_EFFORT=low,
prices 0.33/0.71, EVAL_REQUEST_INTERVAL=20. Groq free tier per model: 100 requests/day, 8,000
tokens/minute (from the x-ratelimit headers), so a full 119-question LLM-judged run does not fit
in a day. gpt-oss writes citations as 【4†L13-L16】; the server and UI rewrite them as [4].
Earlier setup: Gemini through the OpenAI-compatible endpoint, model
gemini-3.5-flash-lite, LLM_EFFORT=low. gemini-3.8-flash and gemini-flash-latest returned 503
"high demand" / timed out on this key (free tier) on 2026-12-19; gemini-3-flash-preview worked
(4.4 s on a 4k-token prompt) if a stronger model is wanted.

Later-phase notes:
- Phase 5: reranking 20 pairs takes ~7 s warm on this CPU (search + query embedding ~20 ms) and
  the first query also loads both models (~25 s). Warm-load at startup; try dynamic int8
  quantization of the cross-encoder and keep it only if the eval's hit rate/MRR hold.
- Phase 5: a stalled provider holds the SSE stream for up to ~3 min (60 s timeout x 3 attempts)
  before the error event; consider a shorter first-token timeout and fewer retries.
- Phase 5 or after eval: running page headers (e.g. "Digital Identity Guidelines ...") sit at the
  start of chunks and snippets; consider stripping lines repeated across most pages at parse time.
- Phase 4: free-tier Gemini rate limits are only shown in the AI Studio dashboard; pace eval calls.
