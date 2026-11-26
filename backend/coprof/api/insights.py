from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from coprof import llm
from coprof.db import get_db
from coprof.models import Course, Feedback, Lecture, Task
from coprof.ratelimit import llm_limit
from coprof.schemas import FeedbackIn, TaskIn, TaskPatch
from coprof.security import owned_course
from coprof.services import analytics, timeline

router = APIRouter(prefix="/api/courses/{course_id}", tags=["feedback-loop", "timeline"])


@router.post("/feedback", status_code=201)
def add_feedback(body: FeedbackIn, c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    if body.lecture_id and (l := db.get(Lecture, body.lecture_id)) and l.course_id != c.id:
        raise HTTPException(422, "Lecture is not in this course")
    f = Feedback(course_id=c.id, **body.model_dump())
    db.add(f)
    db.commit()
    return {"id": f.id}


@router.get("/analytics")
def get_analytics(assessment_id: int | None = None, c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    return analytics.compute(db, c, assessment_id)


@router.post("/analytics/insights", dependencies=[Depends(llm_limit)])
def get_insights(assessment_id: int | None = None, c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    try:
        return analytics.insights(db, c, assessment_id)
    except llm.LLMError as e:
        raise HTTPException(503, str(e)) from e


def task_out(t: Task) -> dict:
    return {k: getattr(t, k) for k in ("id", "course_id", "lecture_id", "kind", "title", "due_date", "status", "auto", "parent_id", "notes")}


@router.get("/tasks")
def list_tasks(c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    return [task_out(t) for t in db.scalars(select(Task).where(Task.course_id == c.id).order_by(Task.due_date.is_(None), Task.due_date, Task.id))]


@router.post("/tasks", status_code=201)
def add_task(body: TaskIn, c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    return task_out(timeline.add_task(db, c, title=body.title, due=body.due_date, kind=body.kind, lecture_id=body.lecture_id, notes=body.notes))


@router.patch("/tasks/{task_id}")
def patch_task(task_id: int, body: TaskPatch, c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    t = db.get(Task, task_id)
    if t is None or t.course_id != c.id:
        raise HTTPException(404, "Task not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(t, k, v)
    db.commit()
    return task_out(t)


@router.delete("/tasks/{task_id}", status_code=204)
def del_task(task_id: int, c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    t = db.get(Task, task_id)
    if t is None or t.course_id != c.id:
        raise HTTPException(404, "Task not found")
    db.delete(t)
    db.commit()


@router.get("/reminders")
def reminders(today: date | None = None, c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    timeline.sync_lecture_tasks(db, c, today)
    return timeline.reminders(db, c, today)
