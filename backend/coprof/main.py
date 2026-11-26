"""FastAPI application entry point (stateless: run N replicas behind a load balancer)."""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from coprof import llm
from coprof.api import assessments, auth, chat, courses, insights, lectures, materials
from coprof.config import ROOT, get_settings
from coprof.db import SessionLocal, init_db
from coprof.jobs import worker_loop
from coprof.observability import ObservabilityMiddleware, setup_logging
from coprof.ratelimit import general_limit

settings = get_settings()
setup_logging(json_logs=settings.env == "prod")
log = logging.getLogger("coprof")
_stop = threading.Event()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if settings.env == "prod" and settings.secret_key.startswith("dev-secret"):
        log.warning("SECRET_KEY is the development default - set a real secret in production!")
    t = None
    if settings.embedded_worker:
        t = threading.Thread(target=worker_loop, args=(_stop,), daemon=True, name="embedded-worker")
        t.start()
    log.info("CoProfessor ready | env=%s llm=%s embeddings=%s vectors=%s", settings.env, llm.engine_name(), settings.embed_provider, settings.vector_store)
    yield
    _stop.set()


app = FastAPI(title="CoProfessor Assistant", version="1.0.0", lifespan=lifespan,
              description="AI co-professor: lecture planning, teaching support, learning trails, assessments, feedback analytics, timeline.")
app.add_middleware(ObservabilityMiddleware)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

for r in (auth.router, courses.router, materials.router, lectures.router, assessments.router, insights.router, chat.router):
    app.include_router(r, dependencies=[Depends(general_limit)])


@app.get("/api/health", tags=["meta"])
def health():
    return {"status": "ok", "env": settings.env, "engine": llm.engine_name(), "embeddings": settings.embed_provider,
            "vector_store": settings.vector_store, "offline_engine": settings.llm_provider == "offline"}


@app.get("/api/ready", tags=["meta"])
def ready(response: Response):
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        return {"ready": True}
    except Exception as exc:  # noqa: BLE001
        response.status_code = 503
        return {"ready": False, "error": str(exc)[:200]}


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# Serve the prebuilt React app (same origin as the API -> no CORS, one process for the demo)
_dist = Path(ROOT / "frontend" / "dist")
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = (_dist / path).resolve()
        if path and f.is_file() and _dist.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(_dist / "index.html")
