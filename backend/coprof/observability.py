"""Structured logging, request ids, Prometheus metrics."""
from __future__ import annotations

import json
import logging
import time
import uuid
from contextvars import ContextVar

from prometheus_client import Counter, Histogram
from starlette.middleware.base import BaseHTTPMiddleware

request_id: ContextVar[str] = ContextVar("request_id", default="-")

REQS = Counter("coprof_http_requests_total", "HTTP requests", ["method", "path", "status"])
LAT = Histogram("coprof_http_latency_seconds", "HTTP latency", ["path"])
LLM_CALLS = Counter("coprof_llm_calls_total", "LLM generations", ["task", "provider"])
LLM_LATENCY = Histogram("coprof_llm_latency_seconds", "LLM latency", ["task"])
JOBS = Counter("coprof_jobs_total", "Background jobs", ["kind", "outcome"])


class JsonFormatter(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        d = {"ts": self.formatTime(r), "level": r.levelname, "logger": r.name, "msg": r.getMessage(), "rid": request_id.get()}
        if r.exc_info:
            d["exc"] = self.formatException(r.exc_info)
        return json.dumps(d)


def setup_logging(json_logs: bool = False) -> None:
    h = logging.StreamHandler()
    h.setFormatter(JsonFormatter() if json_logs else logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [h]
    root.setLevel(logging.INFO)
    for noisy in ("httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _route(request) -> str:
    r = request.scope.get("route")
    return getattr(r, "path", "unmatched")


class ObservabilityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        tok = request_id.set(rid)
        t0 = time.time()
        try:
            resp = await call_next(request)
        finally:
            request_id.reset(tok)
        path = _route(request)
        REQS.labels(request.method, path, resp.status_code).inc()
        LAT.labels(path).observe(time.time() - t0)
        resp.headers["x-request-id"] = rid
        return resp
