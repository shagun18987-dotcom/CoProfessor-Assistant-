"""Versioned artifact storage (plans, teaching support, trails)."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from coprof.models import Artifact


def latest(db: Session, lecture_id: int, kind: str) -> Artifact | None:
    return db.scalars(select(Artifact).where(Artifact.lecture_id == lecture_id, Artifact.kind == kind)
                      .order_by(Artifact.version.desc()).limit(1)).first()


def versions(db: Session, lecture_id: int, kind: str) -> list[Artifact]:
    return list(db.scalars(select(Artifact).where(Artifact.lecture_id == lecture_id, Artifact.kind == kind)
                           .order_by(Artifact.version.desc())))


def save(db: Session, *, course_id: int, lecture_id: int, kind: str, content: dict, model: str,
         origin: str = "ai", retrieved: list | None = None) -> Artifact:
    v = (db.scalar(select(func.max(Artifact.version)).where(Artifact.lecture_id == lecture_id, Artifact.kind == kind)) or 0) + 1
    a = Artifact(course_id=course_id, lecture_id=lecture_id, kind=kind, version=v, model=model, origin=origin,
                 content=content, retrieved=retrieved or [])
    db.add(a)
    db.commit()
    db.refresh(a)
    return a
