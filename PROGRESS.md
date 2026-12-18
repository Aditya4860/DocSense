# Progress

Resume point for the build. See PLAN.md for the phase specs and CLAUDE.md for rules and commands.

## Phases
- [x] Phase 0: Scaffold (checks: pytest, ruff, mypy, eslint, tsc, build, browser shows Backend OK; `docker compose up` not run, Docker is not installed on this machine)
- [x] Phase 1: Ingestion pipeline (unit tests for chunker/parser/BM25/indexer/API; real upload of nist_csf_2_0.pdf reached ready with 32 pages = PyMuPDF and 45 chunks = SQLite = Qdrant = BM25; real-Tesseract test skips locally: Tesseract not installed)
- [ ] Phase 2: Retrieval and answers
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
Phase 2: retrieval and answers. Needs an LLM key for the acceptance curl.
