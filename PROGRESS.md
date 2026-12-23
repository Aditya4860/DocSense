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
- [x] Phase 5: Production polish (deployed 2026-12-21: backend on Render free, frontend on Vercel,
  https://doc-sense-beryl.vercel.app. Live demo answered sample questions with citations in a
  browser walkthrough (answer in 1.3 s, citation opens the PDF page, 6 documents, eval charts,
  390px without overflow, no console errors); rate limit 10/minute returns 429 on the 11th
  question live, and forged X-Forwarded-For / True-Client-IP / X-Real-IP headers no longer reset
  it (CLIENT_IP_HEADER=CF-Connecting-IP; Cloudflare answers 403 to a client-sent
  CF-Connecting-IP); demo mode blocks uploads (403). Lighthouse chat page mobile 94-97 perf /
  100 a11y, desktop 100/100)
- [x] Phase 6: README and showcase (README with live demo link, demo GIF, results table,
  architecture diagram, design decisions, what failed and what changed, limitations, run-locally
  and deploy steps; resume bullets with real numbers. Stranger check automated in CI (`docker`
  job, .github/ci/compose_quickstart.sh): a clean runner writes an LLM into .env (a stand-in
  OpenAI-compatible server), runs `docker compose up --build`, waits for the six samples and
  gets an answer citing [1] in 185 s, limit 600 s)

## Environment notes
- Windows dev machine, no Docker installed: run Qdrant embedded (`QDRANT_URL` empty) for local checks.
- `uv` lives in `%APPDATA%\Python\Python314\Scripts` (added to the user PATH).
- Network is slow (~50–300 KB/s per connection); model and wheel downloads take a while.
- Tesseract 5.4.0 (English) in `C:\Program Files\Tesseract-OCR`, not on the PATH: `.env` sets
  `TESSERACT_CMD` to its full path.

## Decisions
- Sample domain: six NIST AI/cybersecurity standards (public domain). The plan implied RBI circulars,
  but rbi.org.in / rbidocs.rbi.org.in block this machine. Swappable: replace backend/data/samples.

## Next up
All phases pass. Optional follow-ups:
1. Done 2026-12-21: LLM-judged runs of `hybrid` and `hybrid_rerank` on a 40-question subset
   (`--limit 40`, JUDGE_MODEL=qwen/qwen3.8-27b, gpt-oss-120b answering, EVAL_CONCURRENCY=2,
   EVAL_REQUEST_INTERVAL=20; ~25 min each). Runs 39ad272e... (hybrid_rerank: correctness 93.9%,
   faithfulness 97.0%, refusal 100%) and 8659592a... (hybrid: 83.3%, 95.2%, 95.0%), added to
   data/eval_snapshot.json so the demo dashboard shows them. They used ~75 of gpt-oss-120b's 100
   daily requests, which the live demo shares (the allowance refills ~1 request per 14 min).
   A full 119-question judged run, or a `vector` run with the same models for a like-for-like
   comparison, would need several days of quota.
2. Done 2026-12-23: Tesseract 5.4.0 on this machine (`winget install --id
   UB-Mannheim.TesseractOCR`, approved by the user), TESSERACT_CMD set in `.env`; the real-OCR
   test now runs and passes (249 passed, none skipped).
3. Done 2026-12-21: the false refusal of "What is the minimum length for a password used on its
   own?" (best rerank score 0.195, threshold 0.2; the answer passage was retrieved at rank 3).
   On the test set every answerable question's best score is >= 0.87, so the threshold looked
   free; 20 test questions reworded in everyday language found their page for 14 (18 in the
   original wording), and 10 of those 14 scored under 0.2 (down to 0.0007), while "tell me a
   joke" scored 0.91. No threshold separates them, so RERANK_MIN_SCORE now defaults to 0 (off)
   and the LLM's not-covered rule decides. Checked live with gpt-oss-120b: the password question
   is answered (15 characters, cited); the 3 out-of-scope questions the check declined in the
   judged run, and "tell me a joke", are declined by the LLM. "hi" now gets a greeting.
4. Done 2026-12-21: 95 everyday-wording rewordings in data/testset.jsonl (`"wording":
   "everyday"`, `"rewords"`: the original id, same page; 98 written by hand, 3 dropped because
   another page answers them as well, found by checking the misses). Hit rate and MRR stay over
   the documents' wording; `hit_rate_everyday` is new (dashboard chart, runs table, run details
   label; CI gate checks both). Retrieval-only runs of all six configs on the 214 questions
   reproduced the old hit rate and MRR exactly; everyday hit rate: vector 68.4%, hybrid 72.6%,
   hybrid_rerank 77.9%, pool10 75.8%, chunk256 77.9%, chunk128 74.7%. Old databases gain the
   new `evalresult.wording` column on startup (`add_missing_columns` in app/db.py).
5. Done 2026-12-22: synonym list (backend/data/synonyms.yaml, 114 document terms -> everyday
   phrases, SYNONYMS_FILE; empty turns it off; app/retrieval/synonyms.py). Protocol: list written
   from the documents' terms and frozen (each term checked to occur in the chunks); variants
   chosen on dev data (98 document + 95 rewordings), then measured once on 29 held-out everyday
   questions (d001-d029: drafted by qwen/qwen3.8-27b with `python -m eval.testset --everyday` from
   pages no other question uses, 16 of 45 dropped in review before any retrieval). Dev, hit@5:
   hybrid none 69/95, BM25-only 74 (doc 82 = none), BM25+dense 74 (doc 80); hybrid_rerank none
   74, BM25 74, BM25+dense 74, all three stages 78, BM25+reranker 80 (doc 93 = none). Chosen:
   expanded query for BM25 and the reranker, the embedding gets the question as asked. Held out:
   hybrid 20 -> 19, hybrid_rerank 24 -> 25 (only 11 of 29 contain a listed phrase). Full
   retrieval-only runs of all 8 configs on 243 questions (two new: hybrid_no_synonyms,
   hybrid_rerank_no_synonyms); everyday hit rate hybrid_rerank 79.0% -> 84.7%, document wording
   unchanged everywhere (pool10 +1). Gate baseline re-recorded (92.3% / 100% on 30 questions).
   Snapshot: 3 judged runs + the 8 new runs.
6. In progress 2026-12-23: restate the question in the documents' terms before searching.
   Built, off by default: `RESTATE_MODEL` (empty = off; not set on Render) has a small LLM
   rewrite the question with `RESTATE_SYSTEM_PROMPT` (`app/retrieval/rewrite.py`,
   `restated_question`); the embedding, BM25 and the reranker get question + restatement, the
   answer the question alone; Unicode hyphens become ASCII; given up after 5 s or on an LLM
   error. The eval runner does not restate (a full run would exceed a day's quota).
   Measured with a scratchpad script (`restate_experiment.py`, gpt-oss-20b, LLM_EFFORT=low,
   restatements cached) on the 95 dev rewordings, hit@5 / MRR: hybrid base 74 / 0.554,
   BM25 + restatement 76, embedding the restatement instead 74, both replaced 76, question +
   restatement for both (shipped) 80 / 0.609; hybrid_rerank base 80 / 0.648, reranker on the
   question alone 79 / 0.672, reranker on question + restatement too (shipped) 82 / 0.704
   (fixed e001 e063 e066 e078 e084 e096, lost e036 e045 e080 e085).
   The eval runner now restates too: configs `hybrid_restate` and `hybrid_rerank_restate`
   (`restate_model: openai/gpt-oss-20b`), restatements cached in `data/restatements.jsonl` by
   (model, prompt hash, question) and committed (`eval/restatements.py`; a failed call fails the
   run). Seeded with the experiment's 95 rewordings (same model and prompt, same cleanup).
   The dashboard lists each `_restate` config right after its base and draws it in the base's
   colour with a 45° hatch (`restates` in `/eval/configs`; checked with stand-in runs in light
   and dark), so the chart keeps eight colours for ten configs.
   Restating the test set (2026-12-23): Groq refills gpt-oss-20b's 100 requests a day one every
   14.4 minutes (its 429 says "try again in 14m24s"), not at midnight, so the first fetch stored
   44 before the limit: 139 of 243 now. `eval.restatements` now stops on a rejected request,
   reporting what it stored (exit 1). The other 104 (54 in the documents' wording, 21
   unanswerable, all 29 held out) come one at a time as the quota refills, about 25 hours: in
   backend/, repeat `uv run python -m eval.restatements --model openai/gpt-oss-20b --limit 1`
   every 870 s until it reports 0 questions still missing (a background loop runs it).
   Baselines rerun retrieval-only with today's code match the 2026-12-21 `hybrid` and
   `hybrid_rerank` runs on all 243 questions (hits, ranks, refusals), so those stay the
   baselines; the reruns were deleted, as they overlapped and their latencies are not comparable.
   Run the `_restate` configs one at a time on an idle machine; their latency leaves out the
   restatement call (about 3 s live, 5 s timeout).
   Then `python -m eval.run --config hybrid_restate --retrieval-only` and
   `hybrid_rerank_restate` (no new requests), compared per question group (id prefix q, u, e, d)
   with the latest `hybrid` / `hybrid_rerank` runs: (b) the documents' wording must lose nothing;
   (c) the held-out column (d001-d029) is the honest everyday number (the synonym list went
   20 -> 19 of 29 there). The variant is fixed, so seeing both at once tunes nothing.
   Turn it on in render.yaml (`RESTATE_MODEL=openai/gpt-oss-20b`) only if both hold, add the
   runs to the snapshot; the live demo then spends a restatement request per question from that
   model's quota.
7. Done 2026-12-22: private, temporary uploads on the public demo (the user's choice over
   owner-only uploads or none). The browser keeps a random id and sends it as X-Visitor-Id; in
   demo mode documents and conversations store its sha256 (app/visitors.py), a visitor lists and
   searches the shared samples plus their own, sees only their own conversations, deletes only
   their own uploads; file links work by unguessable id. Limits: MAX_UPLOAD_MB=10,
   MAX_UPLOAD_PAGES=30, VISITOR_MAX_DOCUMENTS=3 (0 turns uploads off), UPLOAD_RATE_LIMIT=10/hour
   per address, VISITOR_TTL_MINUTES=120 (app/expiry.py, checked every 5 minutes). Conversations
   were shared between all visitors before this. Fixed on the way: an empty document list searched
   every document in vector and keyword search. Ingestion now reports progress per embedding
   batch and waits as "queued" behind another; the index lock covers only the writes, so a
   delete no longer waits for a slow embedding. Measured locally on one thread: 32 pages in 34 s
   (embedding 27 s), 64 pages in 85 s; the CI render-image job times a 20-page upload at 0.1 CPU.
   Its first run failed within 24 s (most likely memory: uploads were never indexed under 512 MB
   before, since the samples are baked at build time). Measured locally: pdfplumber kept every
   page's layout until the file closed (+149 MB for 32 pages; closing each page: +13 MB), and
   embedding 16 passages per call needs ~70 MB more than 1 (EMBED_BATCH_SIZE, 1 on Render; as
   fast on one thread, 3x slower on all cores, so 16 stays the default). The CI step now writes
   its reason as an annotation on failure (job logs need sign-in) and its timing as a notice.
   With both fixes the job passes: 20 pages in 40-101 s at 0.1 CPU (runner speed varies); API
   peak 417 MB before the upload, 468 MB after (MALLOC_ARENA_MAX=2; the gate is 490 of 512).
   Checked live on 2026-12-22: a 2-page upload ready in ~3 s, its answer cited it and opened its
   page; another visitor (and a request without the header) lists only the 6 samples, gets 404
   deleting it, 403 deleting a sample, "Conversation not found." on its chat link; a 32-page PDF
   is refused with the reason.
8. Done 2026-12-22: asking about one document. Each ready row on the Documents page has an Ask
   link (`/?doc=<id>`) that opens the chat searching that document only; the chat's start screen
   lists the user's own ready documents as cards that narrow the scope the same way (shown
   pressed while chosen, beside 2 sample questions instead of 4). The scope keeps only ready ids
   (`readyScope`), so a deleted document's link searches everything rather than nothing. Checked
   in Edge against a demo-mode API with a stub LLM: the link appears once the upload is ready,
   both sources of a scoped question come from the upload, mobile has no horizontal overflow.
9. Done 2026-12-23: scanned uploads tested in the Render-size container (CI render-image job,
   0.1 CPU / 512 MB): a 5-page PDF of page pictures, every page OCR'd. Found and fixed:
   Debian's Tesseract (OpenMP) started a thread per runner CPU, and under the CPU quota the
   threads starved each other (one page: 226 s against 19 s with OMP_THREAD_LIMIT=1, now set in
   the image); progress sat at 0% through OCR (now weighted per page: a cheap first pass finds the
   pages without a text layer, `parse_milestones` in the indexer); the API held two copies of the
   300-dpi page image while Tesseract ran (now the page goes to Tesseract as a PNG file). Result:
   5 pages in 113-142 s (22-28 s a page, so 10-15 min for 30), container peak 478 MB of
   anonymous memory (API and Tesseract, sampled from the host's cgroup) against 386 MB before,
   OCR'd text holds at least 90% of each original page's words (100% locally), and a search
   restricted to the scan finds the right page. Live on Render the same 5-page scan was ready in
   101 s (8 passages), the progress going 0, 18, 36, 53, 71, 94%.

Deployment (2026-12-21): backend on Render free (https://docsense-api-crfb.onrender.com; the user
cannot use paid plans; Hugging Face Docker Spaces now need PRO), frontend on Vercel
(https://doc-sense-beryl.vercel.app), no Qdrant Cloud, no Supabase. Models moved from
sentence-transformers/PyTorch to fastembed/ONNX (identical eval numbers). `render.yaml` builds the
image with BAKE_SAMPLES=true, BAKE_RERANKER=false and runs RETRIEVAL_MODE=hybrid. The CI job
`render-image` checks that image within 0.1 CPU / 512 MB. Refresh the demo's dashboard data with
`uv run python -m eval.snapshot export data/eval_snapshot.json`. Render secrets (LLM_API_KEY,
CORS_ORIGINS) live in the Render dashboard; CORS_ORIGINS holds the Vercel address.

Phase 5 notes:
- Reranker speed: dynamic int8 quantization tried and dropped (14% faster, reordered results).
  RERANK_POOL=10 measured instead: 91.8% hit rate at 4.3 s p50 vs 94.9% at 7.5 s; stored as the
  `hybrid_rerank_pool10` config. Default stays 20; deploy docs suggest 10 on 2 vCPUs.
- The chat page reads `?c=` from server `searchParams` (not useSearchParams) so it prerenders;
  that and lazy-loading the Markdown renderer took mobile Lighthouse from 81-91 to 94-97.

LLM-judged runs of `hybrid` and `hybrid_rerank` were done on a 40-question subset (Next up, 1);
a full 119-question judged run needs several days of Groq quota. With the API running:
`POST /eval/runs {"config": "hybrid"}`; or stop the API and
`uv run python -m eval.run --config hybrid`.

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
- Phase 5 (done): a stalled provider used to hold the SSE stream for ~3 min; now LLM_TIMEOUT=30
  and LLM_MAX_RETRIES=1.
- Tried 2026-12-23 and dropped: stripping running headers and footers at parse time (blocks among
  a page's first or last 3 that recur, digits aside, on half its pages; 1-4% of each sample's
  text: id + date, title, page number). Retrieval-only on 243 questions, documents' wording /
  everyday: hybrid 82 -> 74 / 93 -> 91, vector 64 -> 61 / 83 -> 80 (rerank not run). The lost
  questions name their document ("According to NIST SP 800-63B, ..."), and the header was each
  passage's only mention of it. Also tried, the other way round: the document's running header
  (bare page numbers excluded) added to the indexed text of every chunk (scratch script, same
  parsed pages, base index reproduced the eval exactly): vector 64 -> 71 / 83 -> 81, hybrid
  82 -> 86 / 93 -> 90. The gains are questions that name their document (LLM-drafted, so the
  set flatters this); the losses are everyday ones, and the GenAI profile has no header to add.
  Not shipped. Done instead (display only, retrieval unchanged): snippets leave running blocks
  out. `app/ingest/headers.py` finds them from a document's chunks at ingestion (a page's first
  chunk starts at its top, its last ends at its foot) into `Document.running_blocks` (JSON, NULL
  = not worked out; ready documents get it from their chunks at startup); `to_sources` drops
  them from a chunk's edges before picking the snippet. Same blocks as the page-level survey on
  all six samples; snippets containing a header, hybrid top 5 over 243 questions: 446 of 1215
  before, 0 after. Checked on a copy of an older database through the API (column added,
  backfilled, snippets clean), and live on Render: "According to the NIST AI RMF, what makes an
  AI system trustworthy?" gave 5 snippets, none with the header, and a cited answer in 1.6 s.
- Phase 4: free-tier Gemini rate limits are only shown in the AI Studio dashboard; pace eval calls.
