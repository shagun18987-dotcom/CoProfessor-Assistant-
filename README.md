# CoProfessor Assistant

Grounded RAG teaching assistant for professors: course materials -> lecture plans, teaching support, learning trails,
assessments with rubric grading, analytics, tasks and an action-taking chat. Every generated item cites the uploaded sources.

## Run the demo (Windows)
Double-click **demo.bat**. First run creates a virtualenv, installs dependencies (live progress bar), seeds synthetic data and opens
http://127.0.0.1:8000 . Login: `prof@demo.edu` / `demo1234`. Needs Python 3.10+. No API key required.

Other scripts: `test.bat`, `eval.bat`, `reset.bat`. Or `python scripts/bootstrap.py [--reset --test --port N --no-browser]`.

## Production
```
cp .env.example .env     # set SECRET_KEY, LLM_PROVIDER/LLM_API_KEY
docker compose up -d --build --scale api=4 --scale worker=3     # http://localhost:8080
```
Kubernetes: `deploy/k8s/coprof.yaml` (HPA, ingress, Qdrant, Redis). Metrics at `/metrics`. Load test: `make load`.

Docs: `docs/ARCHITECTURE.md`, `docs/EVALUATION.md`.
