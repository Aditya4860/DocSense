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
- [ ] Phase 4: Evaluation
- [ ] Phase 5: Production polish
- [ ] Phase 6: README and showcase

## Environment notes
- Windows dev machine, no Docker installed: run Qdrant embedded (`QDRANT_URL` empty) for local checks.
- `uv` lives in `%APPDATA%\Python\Python314\Scripts` (added to the user PATH).
- Network is slow (~50–300 KB/s per connection); model and wheel downloads take a while.

## Decisions
- Sample domain: six NIST AI/cybersecurity standards (public domain). The plan implied RBI circulars,
  but rbi.org.in / rbidocs.rbi.org.in block this machine. Swappable: replace backend/data/samples.

## Next up
Phase 4: evaluation (testset, metrics, eval runner and configs, /eval API, Evaluation page;
the nav link to /eval 404s until then).

Screenshot walkthrough scripts (playwright-core driving the system Edge) lived in the session
scratchpad; re-create them if screenshots need refreshing.

LLM setup in the user's `.env`: Gemini through the OpenAI-compatible endpoint, model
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
