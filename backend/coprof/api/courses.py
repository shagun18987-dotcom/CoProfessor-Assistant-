from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from coprof.db import get_db
from coprof.models import Assessment, Course, Lecture, Source, Task, User
from coprof.ratelimit import llm_limit
from coprof.schemas import CourseIn, CoursePatch, RecalIn
from coprof.security import current_user, owned_course
from coprof.services import schedule, timeline

router = APIRouter(prefix="/api/courses", tags=["courses"])


def course_out(c: Course, db: Session) -> dict:
    return {"id": c.id, "title": c.title, "code": c.code, "description": c.description, "objectives": c.objectives,
            "student_level": c.student_level, "total_lectures": c.total_lectures, "lecture_minutes": c.lecture_minutes,
            "start_date": c.start_date, "end_date": c.end_date, "class_weekdays": c.class_weekdays, "blocked_dates": c.blocked_dates,
            "counts": {"lectures": db.scalar(select(func.count(Lecture.id)).where(Lecture.course_id == c.id)),
                       "sources": db.scalar(select(func.count(Source.id)).where(Source.course_id == c.id)),
                       "assessments": db.scalar(select(func.count(Assessment.id)).where(Assessment.course_id == c.id)),
                       "open_tasks": db.scalar(select(func.count(Task.id)).where(Task.course_id == c.id, Task.status == "open"))}}


@router.post("", status_code=201)
def create(body: CourseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = Course(owner_id=user.id, **body.model_dump())
    db.add(c)
    db.commit()
    return course_out(c, db)


@router.get("")
def list_(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [course_out(c, db) for c in db.scalars(select(Course).where(Course.owner_id == user.id).order_by(Course.id))]


@router.get("/{course_id}")
def get(c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    return course_out(c, db)


@router.patch("/{course_id}")
def patch(body: CoursePatch, c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    data = body.model_dump(exclude_unset=True)
    if "blocked_dates" in data:
        data["blocked_dates"] = [{"date": b["date"].isoformat(), "reason": b["reason"]} for b in data["blocked_dates"]]
    for k, v in data.items():
        setattr(c, k, v)
    db.commit()
    return course_out(c, db)


@router.delete("/{course_id}", status_code=204)
def delete(c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    from sqlalchemy import delete as sa_delete

    from coprof.models import Chunk
    from coprof.rag import retriever
    from coprof.rag.vectorstore import get_store

    for s in db.scalars(select(Source).where(Source.course_id == c.id)):
        get_store().delete_source(s.id)
    db.execute(sa_delete(Chunk).where(Chunk.course_id == c.id))
    db.delete(c)
    db.commit()
    retriever.invalidate(c.id)


@router.post("/{course_id}/recalibrate", dependencies=[Depends(llm_limit)])
def recalibrate(body: RecalIn, c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    from fastapi import HTTPException

    try:
        return schedule.recalibrate(db, c, missed_lecture_ids=body.missed_lecture_ids, blocked_dates=[d.isoformat() for d in body.blocked_dates],
                                    reason=body.reason, new_duration=body.new_duration, apply=body.apply)
    except schedule.ScheduleError as e:
        raise HTTPException(422, str(e)) from e
