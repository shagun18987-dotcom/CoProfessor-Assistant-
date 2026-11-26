# Evaluation (honest numbers)

`python scripts/eval_rag.py --k 5` - 174 synthetic questions over 3 courses (OS, ML, DSA) generated from the knowledge base
(term, paraphrase, example, misconception question kinds). Hashing embeddings, offline engine, no network.

| pipeline | recall@5 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|
| dense (hashing) | 0.937 | 0.841 | 0.5 | 0.8 |
| bm25 | 0.943 | 0.856 | 0.2 | 0.3 |
| hybrid + rerank + MMR | 0.937 | 0.862 | 3.4 | 4.8 |

Reading: on this tiny, vocabulary-controlled corpus BM25 is already near the ceiling, so hybrid shows little recall gain
(slightly better MRR). The benefit of hybrid + cross-encoder reranking appears on larger, noisier, paraphrase-heavy corpora and with
real embeddings (`EMBED_PROVIDER=sentence-transformers`) - re-run the script after switching.
Misconception questions are the weakest kind (0.67-0.73).

Other checks: 34 pytest tests (units, RAG, scheduling, API, jobs). Load test: `scripts/loadtest/locustfile.py` (not run in CI).
