from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from coprof.config import get_settings
from coprof.db import get_db
from coprof.jobs import enqueue
from coprof.models import Course, Source
from coprof.rag import ingest, retriever
from coprof.rag.parsers import SUPPORTED
from coprof.schemas import ResourceIn
from coprof.security import owned_course
from coprof.services import resources

router = APIRouter(prefix="/api", tags=["materials"])


def src_out(s: Source) -> dict:
    return {k: getattr(s, k) for k in ("id", "course_id", "kind", "title", "authors", "year", "filename", "url", "resource_type", "verified",
                                       "approval", "status", "error", "page_count", "chunk_count")}


@router.post("/courses/{course_id}/materials", status_code=202)
async def upload(file: UploadFile = File(...), title: str = Form(""), authors: str = Form(""), year: int | None = Form(None),
                 c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    s = get_settings()
    name = Path(file.filename or "upload").name
    ext = Path(name).suffix.lower()
    if ext not in SUPPORTED:
        raise HTTPException(415, f"Unsupported type {ext or '(none)'}; use {', '.join(sorted(SUPPORTED))}")
    data = await file.read(s.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File exceeds {s.max_upload_mb} MB")
    if not data:
        raise HTTPException(422, "Empty file")
    if ext == ".pdf" and not data.startswith(b"%PDF"):
        raise HTTPException(422, "That does not look like a PDF")
    digest = hashlib.sha256(data).hexdigest()
    if db.scalar(select(Source).where(Source.course_id == c.id, Source.sha256 == digest)):
        raise HTTPException(409, "This file is already in the course")
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    dest = s.upload_dir / f"{uuid.uuid4().hex[:10]}_{safe}"
    dest.write_bytes(data)
    src = Source(course_id=c.id, kind="upload", title=title or Path(name).stem.replace("_", " "), authors=authors, year=year, filename=name,
                 path=str(dest), sha256=digest, approval="approved", status="pending")
    db.add(src)
    db.commit()
    enqueue(db, "ingest", {"source_id": src.id})
    return src_out(src)


@router.get("/courses/{course_id}/materials")
def list_(c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    return [src_out(s) for s in db.scalars(select(Source).where(Source.course_id == c.id).order_by(Source.id))]


def _guard(source_id: int, db: Session, user) -> Source:
    s = db.get(Source, source_id)
    c = db.get(Course, s.course_id) if s else None
    if s is None or c is None or c.owner_id != user.id:
        raise HTTPException(404, "Source not found")
    return s


from coprof.models import User  # noqa: E402
from coprof.security import current_user  # noqa: E402


@router.delete("/materials/{source_id}", status_code=204)
def delete(source_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _guard(source_id, db, user)
    Path(s.path).unlink(missing_ok=True) if s.path else None
    ingest.delete_source(db, s)


@router.post("/materials/{source_id}/reindex", status_code=202)
def reindex(source_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _guard(source_id, db, user)
    s.status = "pending"
    db.commit()
    enqueue(db, "ingest", {"source_id": s.id})
    return src_out(s)


@router.patch("/materials/{source_id}/{decision}")
def decide(source_id: int, decision: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if decision not in ("approve", "reject"):
        raise HTTPException(404)
    s = _guard(source_id, db, user)
    s.approval = "approved" if decision == "approve" else "rejected"
    db.commit()
    retriever.invalidate(s.course_id)
    return src_out(s)


@router.post("/courses/{course_id}/resources", status_code=201)
def add_resource(body: ResourceIn, c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    try:
        v = resources.verify(body.type, body.identifier, body.title)
    except resources.Unverified as e:
        raise HTTPException(422, f"Not added - could not be verified: {e}") from e
    s = Source(course_id=c.id, kind="external", title=v["title"], authors=v["authors"], year=v["year"], url=v["url"], resource_type=body.type,
               verified=True, approval="pending", status="indexed")
    db.add(s)
    db.commit()
    return src_out(s)
