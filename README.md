# DocSense

Ask questions about your PDFs and get answers that cite the exact page, with retrieval and
answer quality measured on a 243-question test set instead of assumed.

**Live demo:** [doc-sense-beryl.vercel.app](https://doc-sense-beryl.vercel.app) (free hosting: after
15 quiet minutes the server sleeps, and the next visit takes about a minute to wake it). Ask about
the six sample PDFs, or upload up to three of your own (30 pages each): only your browser sees
them, and they are deleted after two hours.

![Asking a question: the answer streams in with citation chips, and a chip opens the PDF at the cited page](docs/demo.gif)

- **Cited answers.** Each claim carries a `[n]` marker; clicking it opens the PDF at that page
  with the passage highlighted. Questions the documents don't cover are declined instead of
  answered from the model's memory.
- **Hybrid retrieval.** Dense vectors and BM25 keywords fused with reciprocal rank fusion, then a
  cross-encoder reranker: 94.9% of questions find the answering page in the top 5, against
  65.3% for vector search alone, and 84.7% of questions asked in everyday language, with a
  synonym list adding the documents' terms. An independent LLM judge scores the answers 93.9%
  correct and 97.0% faithful to their sources (40-question subset).
- **Evaluation dashboard.** Hit rate, MRR, refusal accuracy, LLM-judged correctness and
  faithfulness, latency and cost per config, with run history and the failing questions. A CI
  gate fails the build if retrieval quality drops.
- **Any LLM.** OpenAI-compatible APIs (Gemini, Groq, OpenAI, Ollama) or Anthropic, chosen in `.env`.

| Chat | Evaluation | Mobile |
|---|---|---|
| ![Streamed answer](docs/screenshots/chat-answer.png) | ![Evaluation dashboard](docs/screenshots/eval-light.png) | ![Mobile sources](docs/screenshots/mobile-sources.png) |

## Run it locally

You need Docker and an LLM API key. A free [Groq](https://console.groq.com/keys) or
[Google AI Studio](https://aistudio.google.com/apikey) key works; so do OpenAI, a local Ollama,
or Anthropic.

```bash
git clone https://github.com/Aditya4860/DocSense.git && cd DocSense
cp .env.example .env
```

Set two lines in `.env` (Groq shown, whose address is already the default; `.env.example` has
the other providers):

```bash
LLM_API_KEY=<your key>
LLM_MODEL=openai/gpt-oss-120b
```

```bash
docker compose up --build   # then open http://localhost:3000
```

The first build downloads the embedding and reranker models into the image (about 1.1 GB). On
first start the backend ingests the six sample PDFs (NIST AI and cybersecurity standards, 357
pages; about 3 minutes on a laptop CPU). The Documents page shows their progress, and the chat
suggests questions once they are ready. Upload your own PDFs on the Documents page; each row's
Ask button (and a card on the chat's start screen for each of your uploads) opens the chat
searching that one document.

Without Docker (Python 3.11 with [uv](https://docs.astral.sh/uv/), Node 22 with pnpm), with
`QDRANT_URL` left empty as in `.env.example`, Qdrant runs embedded under `backend/storage/qdrant`:

```bash
cd backend
uv sync && uv run python -m app.ingest.load_samples   # ingest the samples once
uv run uvicorn app.main:app --reload                  # API on :8000

cd frontend                                           # in a second terminal
pnpm install && pnpm dev                              # UI on :3000
```

OCR of scanned pages needs [Tesseract](https://github.com/tesseract-ocr/tesseract) (the Docker
image has it); without it, text pages work and image-only pages stay empty. On Windows:
`winget install --id UB-Mannheim.TesseractOCR`, then either add `C:\Program Files\Tesseract-OCR` to
the PATH or set `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` in `.env`.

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
        Rewrite["Rewrite<br/>follow-up"] --> Search["Dense + BM25<br/>(+ synonym terms),<br/>RRF fusion"] --> Rerank["Rerank top 20:<br/>bge-reranker-base"]
        Rerank --> LLM["LLM adapter:<br/>OpenAI-compatible<br/>or Anthropic"] --> Cite["Check citations,<br/>flag 'not covered'"]
    end
    BM25 --> Search
    Qdrant --> Search
```

The eval runner calls the same retrieval, guardrail, prompt and citation code as the chat, so
its numbers describe what users get. Every LLM call goes through one provider interface in
`backend/app/llm/`; retrieval is plain Python (no LangChain or LlamaIndex).

## Evaluation

Quality is measured, not assumed. `backend/data/testset.jsonl` holds 243 questions over the six
sample PDFs: 98 with the page that answers them, 21 the documents don't cover (about half
near-domain, such as vendor certifications or other laws, and half everyday questions), 95 of
the 98 again in everyday wording, and 29 more everyday questions about other pages. The first
119 were drafted by an LLM from random chunks
(`python -m eval.testset`), then hand-checked: questions whose answer appears on several pages,
or that named the wrong document, were dropped or reworded.

Drafted from the text, those questions reuse its terms ("single-factor", "syncable
authenticator", "AAL2"), which flatters keyword search and the reranker. The everyday
rewordings were written by hand as someone who hasn't read the documents would ask: plain words
instead of the documents' terms, no formal document names (an informal one, such as "the
incident response guide", where several documents could answer), and identifiers only when the
question is about one. Each keeps its original's page (`"wording": "everyday"`,
`"rewords": "q006"`); 3 of 98 were dropped because another page answers them as well.

The last 29 are the held-out check for the synonym list (see "Design decisions"), which was
written with the rewordings in view. They were drafted after the list was frozen, by a second
model told to avoid the documents' terms (`python -m eval.testset --everyday`), from pages no
other question uses, and hand-checked before any retrieval ran: 16 of 45 drafts were dropped,
most because another page answers them too.

Each config in `backend/eval/configs/` is run over the whole set with the same retrieval,
guardrail, prompt and citation code the chat uses. The two `_restate` configs first restate each
question with a small LLM, as `RESTATE_MODEL` does in the chat; the restatements are kept in
`backend/data/restatements.jsonl` (by model, prompt and question), so a run repeats exactly and
only questions not stored yet cost an LLM request. On the dashboard chart a restating config
sits right after the config it restates, in that config's colour with a diagonal hatch
(`/eval/configs` names it in `restates`), so ten configs still fit the eight chart colours.

| Metric | How it is measured |
|---|---|
| Hit rate @5 | the expected page is among the 5 retrieved chunks (questions in the documents' wording) |
| Everyday hit rate @5 | the same, for the 124 everyday questions (95 rewordings, 29 held out) |
| MRR | 1 / rank of the first chunk from the expected page (documents' wording) |
| Answer correctness | LLM judge with a fixed 0/1/2 rubric against the reference answer; declining an answerable question scores 0 |
| Faithfulness | LLM judge: is every claim backed by the retrieved sources |
| Refusal accuracy | answered when covered, declined when not |
| p50 / p95 latency | question to finished answer (retrieval alone in retrieval-only runs) |

Results, from retrieval-only runs over all 243 questions (hit rate and MRR over the 98
answerable questions in the documents' wording, everyday hit rate over the 124 everyday ones,
latency of retrieval alone on a laptop CPU):

| Config | Hit rate @5 | Everyday hit rate @5 | MRR | p50 / p95 latency |
|---|---|---|---|---|
| Vector | 65.3% | 66.9% | 0.50 | 15 ms / 19 ms |
| Hybrid (vector + BM25, RRF), no synonyms | 83.7% | 71.8% | 0.64 | 18 ms / 23 ms |
| Hybrid | 83.7% | 75.0% | 0.64 | 20 ms / 24 ms |
| Hybrid + rerank, no synonyms | 94.9% | 79.0% | 0.83 | 6.8 s / 7.9 s |
| Hybrid + rerank | **94.9%** | 84.7% | **0.83** | 6.8 s / 7.7 s |
| Hybrid + rerank, 10 candidates | 92.9% | **85.5%** | 0.81 | 3.6 s / 4.1 s |
| Hybrid + rerank, 256-token chunks | 93.9% | 84.7% | 0.82 | 4.3 s / 4.9 s |
| Hybrid + rerank, 128-token chunks | 86.7% | 80.6% | 0.78 | 2.4 s / 2.9 s |

The everyday column split into the rewordings, which the synonym list was written alongside,
and the 29 held-out questions (questions that found their page):

| Config | Documents' wording (98) | Rewordings (95) | Held out (29) |
|---|---|---|---|
| Hybrid, no synonyms | 82 | 69 | 20 |
| Hybrid | 82 | 74 | 19 |
| Hybrid + rerank, no synonyms | 93 | 74 | 24 |
| Hybrid + rerank | 93 | 80 | 25 |

A full run of the vector config on the first 119 questions, with gemini-3.5-flash-lite answering
and judging its own answers, scored 72.4% correct, 100% faithful and 82.4% refusal accuracy
(3.2 s / 7.9 s from question to finished answer).

LLM-judged runs of the two hybrid configs, on 40 questions evenly spaced through the original 119 (33
answerable, 7 not covered; Groq's free tier allows 100 requests a day per model).
`openai/gpt-oss-120b` answers, as on the live demo, and `qwen/qwen3.8-27b` judges, so no model
grades its own answers. Latency is question to finished answer. The hybrid + rerank run still had
the 0.2 score check, which declined 3 of the 7 out-of-scope questions before the LLM; with the
check off, the LLM declines the same 3.

| Config | Hit rate @5 | MRR | Refusal accuracy | Correctness | Faithfulness | p50 / p95 latency | Cost per question |
|---|---|---|---|---|---|---|---|
| Hybrid (the live demo) | 84.8% | 0.67 | 95.0% | 83.3% | 95.2% | 0.8 s / 1.4 s | $0.0008 |
| Hybrid + rerank | **97.0%** | **0.86** | **100%** | **93.9%** | **97.0%** | 6.6 s / 9.6 s | $0.0008 |

What the numbers say:
- Keyword search matters on standards text full of identifiers ("MS-2.5-001", "PO.5.2"): adding
  BM25 lifts hit rate by 18 points.
- Much of that gain depends on the question using the documents' words. In everyday language,
  and without the synonym list, questions find their page 16 points less often with hybrid +
  rerank (94.9% to 79.0%), and BM25 adds 5 points instead of 18. Vector search alone does
  slightly better on everyday wording (66.9% against 65.3%): embeddings match meaning, and
  plain questions drop the identifiers they blur. The reranker still adds 7 points.
- The synonym list closes part of that gap where it anticipated the wording, and little more.
  On the 95 rewordings it was written alongside, hybrid + rerank finds 80 pages instead of 74,
  and hybrid 74 instead of 69; no question in the documents' wording lost its page in any
  config. On the 29 held-out questions the difference is noise (25 instead of 24 with the
  reranker, 19 instead of 20 without): only 11 of them contain a phrase from the list at all.
- The cross-encoder reranker is the largest single gain (+11 points, MRR 0.64 to 0.83), and the
  most expensive step: scoring 20 passages of 512 tokens takes ~7 s on this CPU.
- Two ways to make reranking cheaper: score fewer candidates (10 instead of 20: 2 points of hit
  rate for 47% less latency, and no loss on everyday wording) or smaller chunks, which split
  answers across chunks (256 tokens: 1 point for 37% less latency; 128 tokens: 8 points). Dynamic int8 quantization of the reranker
  was tried and dropped: 14% faster on this CPU, and it reordered the top results.
- Most wrong answers are declines, not inventions: 21 of the vector config's 24 incorrect answers
  are "not covered" replies after retrieval missed the page. Faithfulness at 100% says the model
  stays within its sources, but the judge is the same small model, so read it as an upper bound.
- With the reranker, none of the 33 answerable questions got a wrong answer: four got half credit
  for leaving out a detail the reference includes, and all 7 out-of-scope questions were
  declined. Without it, each of the three wrong answers follows a retrieval miss: two answerable
  questions were declined and one was answered from the wrong passage. The model still declined
  all 7 out-of-scope questions by itself, with no reranker guardrail.
- The separate judge is strict rather than lenient: it took points off for a dropped qualifier
  or a small claim the sources don't make. On Groq the LLM typically answers in under a second,
  so reranking on the CPU is nearly all of hybrid + rerank's 6.6 s.

```bash
cd backend
uv run python -m eval.run --config configs/hybrid_rerank.yaml   # one config; prints the table
uv run python -m eval.run --config hybrid --retrieval-only      # no LLM, no cost
JUDGE_MODEL=qwen/qwen3.8-27b uv run python -m eval.run --config hybrid --limit 40   # the judged runs
uv run python -m eval.gate                                      # the CI check below
```

Runs are stored in SQLite and shown on the Evaluation page (`/eval`), which can also start
them. With embedded Qdrant, stop the API before running the CLI. On a free tier, set
`EVAL_REQUEST_INTERVAL` (seconds between LLM calls) and `EVAL_CONCURRENCY`.

CI runs a retrieval-only gate on an evenly spaced 30-question subset and fails if either hit
rate @5 (documents' wording or everyday) drops more than 3 points below
`backend/eval/baseline.json` (`python -m eval.gate --update` records a new baseline).

## Design decisions

- **Chunks never cross a page boundary.** A citation then names one page, and the viewer can
  open it and highlight the passage. 512-token chunks with 64 overlap won on the test set:
  256 tokens lost 1 point of hit rate, 128 tokens lost 8.
- **Hybrid search before a reranker.** Standards text is full of identifiers that embeddings
  blur ("PO.5.2", "MS-2.5-001"); BM25 matches them exactly. Reciprocal rank fusion merges the two
  lists without tuning score scales, and the cross-encoder reads question and passage together
  to order the top 20.
- **A synonym list for keyword search and the reranker, not the embedding.** People say
  "passkey" where the standard says "syncable authenticator". `backend/data/synonyms.yaml` maps
  114 of the documents' terms to everyday phrases; when a question contains one, the term is
  appended to the query that BM25 and the cross-encoder see. The embedding gets the question as
  asked: expanding it too lost 2 questions in the documents' wording without the reranker, and 2
  everyday ones with it (measured on the rewordings, before the held-out questions). The list
  belongs to the sample documents: point `SYNONYMS_FILE` at your own, or leave it empty to turn
  expansion off.
- **Restating the question, off until it is measured.** A synonym list only knows the phrases
  its author thought of. With `RESTATE_MODEL` set, a small LLM first rewrites each question in the
  documents' technical terms (one fixed prompt, Unicode hyphens made ASCII so IDs like
  MG-2.4-002 match). The embedding, BM25 and the reranker get the question plus that
  restatement; the answer gets the question as asked. On the 95 everyday rewordings, with
  `openai/gpt-oss-20b`, hybrid search found the page for 80 instead of 74 (MRR 0.55 to 0.61),
  and hybrid + rerank for 82 instead of 80 (MRR 0.65 to 0.70). Weaker variants: adding it to
  BM25 alone found 76; embedding the restatement instead of the question 74, or 76 with BM25
  getting both; leaving the reranker on the question alone 79. It costs one short LLM call (3 s
  in a test from a laptop, connection included; given up after 5 s, and an error only means
  searching without it), and it stays off on the live demo until it is checked on the
  documents' own wording and on the 29 held-out questions.
- **Decline when the sources don't answer.** The prompt allows an answer only from the numbered
  sources, and otherwise a fixed "not covered" reply that the chat marks as a decline. Skipping
  the LLM when the best reranker score is low is still a setting (`RERANK_MIN_SCORE`), off by
  default because it declined real questions (see "What failed").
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
  the order of the top results, so it was dropped. Scoring 10 candidates instead of 20 is 47%
  faster for 2 points of hit rate; it is a setting (`RERANK_POOL`).
- **A stalled LLM provider held the answer stream for 3 minutes** (60 s timeout, 3 attempts).
  Now 30 s and one retry, both configurable, then a clear error in the chat.
- **The LLM-drafted test set had mistakes.** Some questions had answers on several pages, or
  named the wrong document; they were reworded or dropped by hand before any run counted.
- **The synonym list mostly helped the questions it was written alongside.** It gained 6 points
  on the everyday rewordings and nothing measurable on 29 fresh questions from another model. A
  hand-written list matches the phrases its author thought of; new questions describe the same
  idea in other words ("confidently give wrong answers" for confabulation), and a list shared by
  six documents can add the wrong sense ("recovery code" pulled in the CSF's Recover function).
  It stays on because it never cost a question, but it is not the fix for the vocabulary gap.
- **Stripping running headers cost retrieval.** Every sample page repeats the document's id,
  title and date, and a page number. Dropping those blocks at parse time removed 1-4% of the
  text and cost hybrid search 8 of the 98 questions in the documents' wording (82 to 74) and
  vector search 3: questions say "According to NIST SP 800-63B, ...", and the header was the only
  place a passage named its document. The other way round, adding the header to every passage's
  indexed text found 4 more of those 98 with hybrid search but 3 fewer of the 124 everyday
  questions, so the passages stay as the pages have them. Only the snippets shown with an answer
  leave them out: 37% of them used to start with a header or page number.
- **The refusal threshold only worked on the test set's wording.** Declining with no LLM call
  when the best reranker score was under 0.2 never declined an answerable test question: their
  best passages all scored 0.87 or more, because the questions reuse the documents' terms.
  Users don't: "What is the minimum length for a password used on its own?" scored 0.195, as
  the document says "single-factor". 20 test questions reworded in everyday language still
  found their page for 14, but 10 of those 14 scored under 0.2, as low as 0.0007, while "tell
  me a joke" scored 0.91. No threshold separates the two, so the check is now off by default and
  the LLM's not-covered rule decides. It answers the password question (15 characters, cited)
  and declines the off-topic questions the threshold used to catch.
- **Free-tier rate limits broke evaluation runs.** Added pacing between LLM calls, concurrent
  questions with retrieval kept sequential (so latency stays comparable), and retrieval-only
  runs that need no LLM.
- **The planned free host disappeared, and the next one was too small.** Hugging Face Spaces now
  needs a paid plan for Docker apps, and Render's free plan has 512 MB, less than PyTorch alone
  uses with the models loaded. Both models now run on ONNX Runtime (fastembed): the same vectors
  (cosine 1.0000 against PyTorch) and reranker scores (within 1e-7), the same hit rate and MRR
  in a full re-run, no PyTorch in the image. The demo leaves out the reranker and ships its index
  inside the image.
- **The live rate limit could be dodged.** Render keeps whatever `X-Forwarded-For` a client
  sends at the front of that header, and uvicorn trusted the first entry, so a made-up header
  bought a fresh limit on every request. The limit now reads `CF-Connecting-IP`, which
  Cloudflare (in front of Render) writes itself and refuses from clients. Checked on the live
  demo: forged `X-Forwarded-For`, `True-Client-IP` and `X-Real-IP` headers all still get a 429.
- **The CI gate's own runs filled the dashboard.** The gate now deletes its run after measuring.
- **Mobile Lighthouse performance was 81-91.** Reading the conversation id on the server let the
  chat page prerender, and the Markdown renderer loads lazily: now 94-97, and accessibility 100
  after replacing tabs that had no tab panels with a segmented control.

## Limitations

- English only: the embedding and reranker models are English models.
- Reranking on CPU dominates latency (4-9 s per question before the LLM starts). A GPU, or a
  smaller reranker, would bring it under a second.
- Judge scores for the hybrid configs rest on one LLM judge and 40 questions (33 answerable):
  each answerable question is worth 3 points of correctness. The vector run was judged by the
  model that answered it, so its faithfulness is likely lenient.
- Test-set labels were re-checked for retrieval misses only, so hit rate may be slightly high.
- The everyday rewordings were written by one person and, like the rest of the set, re-checked
  for retrieval misses only. They show the size of the vocabulary gap (16 points for hybrid +
  rerank without synonyms), not how real users phrase every question. The synonym list narrows
  it only for wording it anticipated; asking the LLM to restate the question in the documents'
  terms before searching (one more call per question) is the next thing to measure, and 29
  held-out questions can only show large effects.
- One backend process: uploads are ingested one at a time in a background thread, not a job
  queue, and the rate limits are counted in memory. Embedded Qdrant (local dev) allows one
  process at a time.
- No accounts. Run locally or privately, anyone who can reach the app shares one library and
  can upload and delete. The public demo (`DEMO_MODE=true`) gives each browser a private space
  instead, keyed by a random id the browser keeps rather than a login: clearing site data loses
  access to it, and a visitor's PDF opens for anyone given its unlisted file link. Those uploads
  live on Render's wiped-on-sleep disk and are deleted after two hours anyway.
- Indexing an upload on the demo's 0.1 CPU is slow (embedding dominates): a 20-page PDF takes
  40-100 s, hence the 30-page limit and the progress shown while it runs. Scanned pages are
  slower still: OCR takes 20-30 s a page there, so a 30-page scan needs 10-15 minutes.
- Answers cite pages, not exact lines; the viewer highlights the cited passage within the page.

## Deploy

The public demo is free on both ends: the backend on [Render](https://render.com)'s free plan
(0.1 CPU, 512 MB RAM) and the frontend on [Vercel](https://vercel.com)'s Hobby plan.

512 MB is too little for the reranker, so the demo runs the `hybrid` config (dense + BM25,
83.7% hit rate @5 instead of 94.9% with the reranker; see Evaluation). Both models run on ONNX
Runtime through fastembed, which needs a fraction of PyTorch's memory, and the image is built
with `BAKE_SAMPLES=true`: the six samples are indexed into embedded Qdrant and the measured
evaluation runs are imported at build time. Render's disk is wiped whenever a free service
sleeps (after 15 minutes without visitors), so nothing has to be rebuilt on a 0.1 CPU at start.
CI builds this exact image and runs it inside 0.1 CPU and 512 MB before anything is deployed,
including indexing a 20-page upload.

In demo mode the samples are read-only and evaluation runs are off, but visitors can upload:
each browser sends a random id (`X-Visitor-Id`) and sees the samples plus only its own uploads
and conversations (`backend/app/visitors.py`). The Blueprint caps uploads at 10 MB and 30 pages,
three per visitor and 10 an hour per address, and deletes them after 120 minutes
(`VISITOR_MAX_DOCUMENTS=0` turns uploads off without a redeploy).

1. **Backend (Render)**: sign in with GitHub, choose *New > Blueprint* and pick this repository.
   `render.yaml` describes the service; Render asks for two values:
   - `LLM_API_KEY`: a [Groq](https://console.groq.com/keys) key (free tier)
   - `CORS_ORIGINS`: the Vercel address from step 2, e.g. `https://docsense.vercel.app`
     (enter `http://localhost:3000` for now if Vercel isn't set up yet, and change it under
     *Environment* later; several addresses are separated with commas)

   The first build takes several minutes (models and sample index). The API is then at
   `https://docsense-api.onrender.com` (or the name Render shows).
2. **Frontend (Vercel)**: sign in with GitHub, *Add New > Project*, import this repository, set
   the root directory to `frontend`, and add the environment variable
   `NEXT_PUBLIC_API_URL=<the Render address>` (optionally `NEXT_PUBLIC_GITHUB_URL`).
3. Put the Vercel address into `CORS_ORIGINS` on Render if you used a placeholder.

A sleeping service takes about a minute to wake; the site shows a "Starting the server" notice
meanwhile. The Blueprint sets `CLIENT_IP_HEADER=CF-Connecting-IP`: Render runs behind Cloudflare,
which writes the visitor's address into that header, so the per-IP rate limit counts visitors
rather than Render's proxies, and a made-up `X-Forwarded-For` doesn't reset it.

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
  history, document scope (one click from a document's Ask button or the start screen's cards
  for your own uploads), feedback and copy; a documents page with drag-and-drop upload,
  live status and delete; dark mode and a tabbed mobile layout. Screenshots in
  `docs/screenshots/`.
- Phase 4 (evaluation): done. A hand-checked 243-question test set (95 everyday rewordings and 29
  held-out everyday questions), hit rate @5 for both wordings, MRR, refusal
  accuracy, latency, cost and an LLM judge (correctness, faithfulness) with a fixed rubric; ten
  YAML configs (two with the synonym list off, two restating questions) run from the CLI or the Evaluation page (stat cards with change vs the previous
  run, a comparison chart, run history and per-question results); a CI gate fails the build when
  either retrieval hit rate drops more than 3 points. LLM-judged runs of both hybrid configs on a
  40-question subset (gpt-oss-120b answering, qwen3.8-27b judging).
- Phase 5 (production polish): done and deployed. Per-IP rate limit on questions (429 with
  Retry-After, keyed on Cloudflare's `CF-Connecting-IP` on Render), upload type and size checks,
  request ids and JSON logs, cached query embeddings, models loaded at startup, interrupted
  ingestion resumed, `DEMO_MODE`, models baked into the backend image. Lighthouse on the chat
  page: mobile 94-97 performance and 100 accessibility, desktop 100 and 100. Later: private,
  temporary uploads for each demo visitor (own documents and conversations, size, page, count
  and rate limits, expiry), with indexing progress on the Documents page.
- Deployment: [live demo](https://doc-sense-beryl.vercel.app), backend on Render's free plan and
  frontend on Vercel. Models run on ONNX Runtime so the backend fits 512 MB; the image ships the
  samples and evaluation runs; CI runs that image inside 0.1 CPU and 512 MB; the site shows a
  "Starting the server" notice while the free plan wakes up.
- Phase 6 (README and showcase): done. Pitch, live demo, demo GIF, architecture diagram, results,
  design decisions, what failed and what changed, limitations, run-locally and deploy steps. CI
  runs the quick start on a clean machine (`docker compose up --build` with an LLM in `.env`)
  and requires a cited answer within 10 minutes: it takes about 3.
- Open: restating each question in the documents' terms before search (`RESTATE_MODEL`, built
  and tested, off by default and on the demo; see "Design decisions"). It is turned on only if,
  over the whole test set, it loses nothing on the documents' own wording and helps the 29
  held-out questions. The test set's restatements are being stored from gpt-oss-20b's free
  quota, which refills one request every 14.4 minutes
  (`uv run python -m eval.restatements --model openai/gpt-oss-20b --limit 1` until it reports 0
  missing); then `uv run python -m eval.run --config hybrid_restate --retrieval-only` and the
  same for `hybrid_rerank_restate` measure it with no further requests.
