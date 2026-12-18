# Progress

Resume point for the build. See PLAN.md for the phase specs and CLAUDE.md for rules and commands.

## Phases
- [x] Phase 0: Scaffold (checks: pytest, ruff, mypy, eslint, tsc, build, browser shows Backend OK; `docker compose up` not run, Docker is not installed on this machine)
- [x] Phase 1: Ingestion pipeline (unit tests for chunker/parser/BM25/indexer/API; real upload of nist_csf_2_0.pdf reached ready with 32 pages = PyMuPDF and 45 chunks = SQLite = Qdrant = BM25; real-Tesseract test skips locally: Tesseract not installed)
- [ ] Phase 2: Retrieval and answers (code and tests done; waiting on an LLM key for the
  real-LLM acceptance curl, see Next up)
- [ ] Phase 3: Frontend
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
Phase 2 acceptance: with a real LLM configured in `.env`, start the API and run
`curl -N -X POST localhost:8000/chat -H "Content-Type: application/json" -d '{"question":"..."}'`
for a sample-doc question (expect a cited answer) and an unrelated one (expect the not-covered
sentence). If both pass: update README Status, commit, tick Phase 2, start Phase 3.

Phase 2 state so far:
- 82 tests pass (1 skipped: real Tesseract); ruff, format, mypy clean. LLM and reranker mocked.
- HTTP smoke test with a stand-in OpenAI-compatible server on the six loaded samples passed:
  SSE order status/sources/token/done, invalid [7] stripped, sources = SP 800-63B p.16/24/49,
  unrelated question refused without an LLM call, follow-up rewritten, feedback and
  conversation endpoints work. Smoke-test conversations were deleted from the dev DB afterwards.
- Real bge-reranker-base outputs sigmoid probabilities (relevant 0.78, unrelated 0.00), so the
  0.2 refusal threshold is meaningful.

Later-phase notes:
- Phase 5: reranking 20 pairs takes ~7 s warm on this CPU (search + query embedding ~20 ms) and
  the first query also loads both models (~25 s). Warm-load at startup; try dynamic int8
  quantization of the cross-encoder and keep it only if the eval's hit rate/MRR hold.
- Phase 5 or after eval: running page headers (e.g. "Digital Identity Guidelines ...") sit at the
  start of chunks and snippets; consider stripping lines repeated across most pages at parse time.
