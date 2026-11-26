from coprof import jobs
from coprof.db import SessionLocal
from coprof.models import Job


def test_unknown_job_fails_permanently():
    with SessionLocal() as db:
        j = jobs.enqueue(db, "nope", {})
        jid = j.id
    jobs.drain()
    with SessionLocal() as db:
        j = db.get(Job, jid)
        assert j.status == "failed" and "unknown job" in j.error


def test_claim_is_exclusive():
    with SessionLocal() as db:
        jobs.enqueue(db, "nope", {})
    with SessionLocal() as a, SessionLocal() as b:
        ja, jb = jobs.claim(a), jobs.claim(b)
        assert ja is not None and (jb is None or jb.id != ja.id)
    jobs.drain()
