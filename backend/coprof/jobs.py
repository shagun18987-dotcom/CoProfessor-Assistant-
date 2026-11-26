"""Durable DB-backed job queue + worker.

Many workers can run at once: on PostgreSQL rows are claimed with SELECT ... FOR UPDATE SKIP LOCKED; on SQLite a
single conditional UPDATE does the same. Failed jobs retry with exponential back-off, stale locks are reclaimed.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from coprof.db import SessionLocal
from coprof.models import Job

log = logging.getLogger(__name__)
STALE = timedelta(minutes=10)
_wake = threading.Event()


def enqueue(db: Session, kind: str, payload: dict) -> Job:
    j = Job(kind=kind, payload=payload)
    db.add(j)
    db.commit()
    _wake.set()
    return j


def claim(db: Session) -> Job | None:
    now = datetime.now(timezone.utc)
    q = (select(Job).where(((Job.status == "queued") & (Job.run_after <= now)) |
                           ((Job.status == "running") & (Job.locked_at < now - STALE)))
         .order_by(Job.id).limit(1))
    if db.bind.dialect.name == "postgresql":
        q = q.with_for_update(skip_locked=True)
    job = db.scalars(q).first()
    if job is None:
        return None
    res = db.execute(update(Job).where(Job.id == job.id, Job.status == job.status)
                     .values(status="running", locked_at=now, attempts=Job.attempts + 1))
    db.commit()
    if res.rowcount != 1:  # lost the race (SQLite / non-locking path)
        return None
    db.refresh(job)
    return job


def _handle(db: Session, job: Job) -> None:
    if job.kind == "ingest":
        from coprof.rag.ingest import ingest_source

        ingest_source(db, job.payload["source_id"])
    else:
        raise ValueError(f"unknown job kind {job.kind}")


def run_once() -> bool:
    from coprof.observability import JOBS

    with SessionLocal() as db:
        job = claim(db)
        if job is None:
            return False
        try:
            _handle(db, job)
            job.status, job.error = "done", ""
            JOBS.labels(job.kind, "done").inc()
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            job = db.get(Job, job.id)
            job.error = str(exc)[:500]
            if job.attempts >= job.max_attempts or isinstance(exc, ValueError):
                job.status = "failed"
                JOBS.labels(job.kind, "failed").inc()
            else:
                job.status = "queued"
                job.run_after = datetime.now(timezone.utc) + timedelta(seconds=2 ** job.attempts * 5)
                JOBS.labels(job.kind, "retry").inc()
            log.warning("job %s failed: %s", job.id, exc)
        db.commit()
        return True


def worker_loop(stop: threading.Event, idle: float = 2.0) -> None:
    log.info("worker started")
    while not stop.is_set():
        try:
            if not run_once():
                _wake.wait(idle)
                _wake.clear()
        except Exception:  # noqa: BLE001
            log.exception("worker error")
            time.sleep(2)
    log.info("worker stopped")


def drain() -> int:
    """Run queued jobs inline until empty (used by seed scripts and tests)."""
    n = 0
    while run_once():
        n += 1
    return n
