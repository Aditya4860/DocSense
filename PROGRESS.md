# Progress

Resume point for the build. See PLAN.md for the phase specs and CLAUDE.md for rules and commands.

## Phases
- [x] Phase 0: Scaffold (checks: pytest, ruff, mypy, eslint, tsc, build, browser shows Backend OK; `docker compose up` not run, Docker is not installed on this machine)
- [ ] Phase 1: Ingestion pipeline
- [ ] Phase 2: Retrieval and answers
- [ ] Phase 3: Frontend
- [ ] Phase 4: Evaluation
- [ ] Phase 5: Production polish
- [ ] Phase 6: README and showcase

## Environment notes
- Windows dev machine, no Docker installed: run Qdrant embedded (`QDRANT_URL` empty) for local checks.
- `uv` lives in `%APPDATA%\Python\Python314\Scripts` (added to the user PATH).
- Network is slow (~50–300 KB/s per connection); model and wheel downloads take a while.

## Next up
Phase 1: ingestion pipeline.
