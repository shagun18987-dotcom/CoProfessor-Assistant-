"""Phase 1 teaching support + Phase 2 learning trails."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from coprof import llm
from coprof.models import Course, Lecture, Source
from coprof.services import artifacts, prompts
from coprof.services.planner import _generate


def generate_support(db: Session, course: Course, lecture: Lecture):
    out, retrieved, bad = _generate(db, "teaching_support", course, lecture, {}, prompts.support)
    out["fabricated_citations_removed"] = bad
    return artifacts.save(db, course_id=course.id, lecture_id=lecture.id, kind="support", content=out, model=llm.engine_name(), retrieved=retrieved)


def generate_trail(db: Session, course: Course, lecture: Lecture):
    ext = [f"{s.title}" + (f" ({s.authors})" if s.authors else "") for s in
           db.scalars(select(Source).where(Source.course_id == course.id, Source.kind == "external", Source.approval == "approved"))]
    out, retrieved, bad = _generate(db, "trail", course, lecture, {"external": ext}, prompts.trail)
    out["topic"] = lecture.topic
    out["fabricated_citations_removed"] = bad
    return artifacts.save(db, course_id=course.id, lecture_id=lecture.id, kind="trail", content=out, model=llm.engine_name(), retrieved=retrieved)
