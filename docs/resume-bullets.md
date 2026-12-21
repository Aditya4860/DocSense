# Resume bullets

Numbers come from the evaluation runs in the README (243-question test set over six NIST PDFs).
Pick three or four.

- Built DocSense, a RAG system over PDFs (FastAPI, Qdrant, Next.js) that answers with page-level
  citations and opens the cited page with the passage highlighted.
- Raised retrieval hit rate @5 from 65.3% to 94.9% (MRR 0.50 to 0.83) by combining dense and BM25
  search with reciprocal rank fusion and a cross-encoder reranker, measured on a hand-checked
  119-question test set.
- Measured the vocabulary gap with 124 everyday-language questions: the best config falls from
  94.9% to 79.0% hit rate when questions avoid the documents' terms, and keyword search's
  18-point gain shrinks to 5; CI now gates both hit rates.
- Added query expansion from a 114-term synonym list (keyword search and reranker only, chosen
  over 4 variants): +6 points on the everyday questions it was written alongside with no loss
  elsewhere, and a held-out check on 29 questions drafted by a second model showed no
  measurable gain, reported as such.
- Built an evaluation harness and dashboard (hit rate, MRR, refusal accuracy, LLM-judged
  correctness and faithfulness, p50/p95 latency, cost per answer) comparing eight retrieval and
  chunking configs; a retrieval-only CI gate fails the build on a drop of more than 3 points.
- Found that a reranker-score refusal threshold, harmless on the test set, would have declined 10
  of 14 questions reworded in everyday language even though their answer was retrieved; moved
  the decision to the LLM's not-covered rule (every out-of-scope question still declined) and
  checked every citation against the sources the model was given.
- Cut reranking latency 47% (6.8 s to 3.6 s p50) for a 2-point hit-rate cost by sizing the
  candidate pool, after measuring and rejecting int8 quantization (14% faster, reordered results).
- Shipped production features: per-IP rate limiting, request ids with structured JSON logs,
  model warm-up, a provider-agnostic LLM layer (Gemini, Groq, OpenAI, Ollama, Anthropic),
  non-root multi-stage Docker images; Lighthouse 94-97 performance and 100 accessibility on mobile.
- Deployed a free public demo (Render, Vercel) by moving both models from PyTorch to ONNX
  Runtime, so the backend fits 512 MB and 0.1 CPU with identical retrieval scores; CI runs the
  exact image under those limits. https://doc-sense-beryl.vercel.app
- Measured 93.9% answer correctness and 97% faithfulness for the hybrid + rerank config with an
  independent LLM judge (a different model from the one answering), with every out-of-scope
  question declined (40-question subset).
