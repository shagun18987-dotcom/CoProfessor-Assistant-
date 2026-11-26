.PHONY: demo test eval up down data frontend lint load
demo:       ; python scripts/bootstrap.py
test:       ; cd backend && python -m pytest -q
eval:       ; python scripts/eval_rag.py --k 5
data:       ; python scripts/generate_synthetic_data.py
frontend:   ; cd frontend && npm ci && npm run build
up:         ; docker compose up -d --build
down:       ; docker compose down
load:       ; locust -f scripts/loadtest/locustfile.py --host http://localhost:8000
