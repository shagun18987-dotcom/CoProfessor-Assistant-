# Architecture

Spec: the phase documents of github.com/poojan2312/CoProfessor-Assistant (P1 course/plan/teaching support, P2 learning trails,
P3 assessments + grading, P4 analytics, P5 tasks/reminders). This project implements all five as one service.

```
React SPA --> nginx --> FastAPI (N replicas) --> PostgreSQL | SQLite (demo)
                              |  \-> Qdrant | in-process LocalStore
                              |  \-> Redis (rate limit)   \-> LLM provider (offline | gemini | openai-compat | anthropic)
                       DB job queue (SKIP LOCKED) <-- worker replicas (ingest, generation)
```

## Key decisions
- **Grounding first**: retrieved passages are tagged [S1..Sk]; the model may only cite tags; `enforce()` strips fabricated tags;
  citation labels come from DB metadata; uncited items are labelled "Model suggestion - not from your sources".
- **Hybrid retrieval**: dense + BM25 -> RRF -> rerank (lexical or cross-encoder) -> MMR for diversity.
- **Deterministic where it should be**: minute allocation (largest remainder, 2-min floor), schedule recalibration
  (preview then apply), versioned artifacts.
- **Chat**: one LLM call -> {reply, action, args}; args validated by Pydantic and executed via the same services as REST;
  ambiguity -> clarification; applying a schedule requires a prior preview.
- **Scale path**: stateless API replicas; queue in the DB (no extra broker); workers scale independently; vector store and
  rate limiter swap to Qdrant / Redis via env; HPA manifests in `deploy/k8s`.

## Stack vs original
Backend FastAPI+SQLAlchemy (swappable DB), pluggable LLM/embeddings instead of a single hosted vendor, React+Vite frontend,
Prometheus metrics, JSON logs, request IDs, JWT auth.

## Known limitations
- Offline engine is extractive, not generative; use a hosted/local LLM for fluent output.
- Docker, k8s, Qdrant, Redis, Postgres and hosted-LLM paths are written but not exercised end to end here.
- Uploads need a shared volume or object storage across hosts.
