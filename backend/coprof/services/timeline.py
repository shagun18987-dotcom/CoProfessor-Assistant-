"""Phase 5b: teaching timeline - tasks, auto prep-reminders, what's due."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from coprof.models import Course, Lecture, Task
from coprof.services import artifacts

PREP = {
    "quiz": [(7, "Draft quiz questions"), (3, "Review and approve the quiz"), (1, "Publish / print the quiz")],
    "assignment": [(10, "Draft assignment brief"), (5, "Prepare marking rubric"), (1, "Announce the deadline to students")],
    "exam": [(14, "Draft question paper"), (7, "Moderate the paper"), (2, "Finalise and print")],
}


def add_task(db: Session, course: Course, *, title: str, due: date | None, kind: str = "task", lecture_id: int | None = None,
             notes: str = "", today: date | None = None) -> Task:
    t = Task(course_id=course.id, title=title, due_date=due, kind=kind, lecture_id=lecture_id, notes=notes)
    db.add(t)
    db.commit()
    db.refresh(t)
    today = today or date.today()
    if due and kind in PREP:
        for days, label in PREP[kind]:
            d = due - timedelta(days=days)
            if d >= today:
                db.add(Task(course_id=course.id, kind="prep", title=f"{label}: {title}", due_date=d, auto=True, parent_id=t.id))
        db.commit()
    return t


def sync_lecture_tasks(db: Session, course: Course, today: date | None = None) -> int:
    """Idempotently create 'review/generate plan' tasks for upcoming dated lectures."""
    today = today or date.today()
    existing = {(t.lecture_id, t.kind) for t in db.scalars(select(Task).where(Task.course_id == course.id, Task.auto == True))}  # noqa: E712
    n = 0
    for l in db.scalars(select(Lecture).where(Lecture.course_id == course.id, Lecture.status == "planned", Lecture.scheduled_date >= today)):
        if (l.id, "lecture-prep") in existing:
            continue
        has_plan = artifacts.latest(db, l.id, "plan") is not None
        title = f"Review plan for lecture {l.seq_no}: {l.topic}" if has_plan else f"Generate and review plan for lecture {l.seq_no}: {l.topic}"
        due = l.scheduled_date - (timedelta(days=1) if has_plan else timedelta(days=3))
        db.add(Task(course_id=course.id, lecture_id=l.id, kind="lecture-prep", title=title, due_date=max(due, today), auto=True))
        n += 1
    db.commit()
    return n


def reminders(db: Session, course: Course, today: date | None = None) -> dict:
    today = today or date.today()
    open_ = list(db.scalars(select(Task).where(Task.course_id == course.id, Task.status == "open").order_by(Task.due_date)))

    def row(t):
        return {"id": t.id, "title": t.title, "kind": t.kind, "due_date": t.due_date.isoformat() if t.due_date else None,
                "days": (t.due_date - today).days if t.due_date else None, "auto": t.auto}
    overdue = [row(t) for t in open_ if t.due_date and t.due_date < today]
    soon = [row(t) for t in open_ if t.due_date and today <= t.due_date <= today + timedelta(days=7)]
    later = [row(t) for t in open_ if t.due_date and t.due_date > today + timedelta(days=7)]
    unplanned = [{"lecture_id": l.id, "seq_no": l.seq_no, "topic": l.topic, "date": l.scheduled_date.isoformat(), "days": (l.scheduled_date - today).days}
                 for l in db.scalars(select(Lecture).where(Lecture.course_id == course.id, Lecture.status == "planned",
                                                           Lecture.scheduled_date >= today, Lecture.scheduled_date <= today + timedelta(days=7)))
                 if artifacts.latest(db, l.id, "plan") is None]
    return {"today": today.isoformat(), "overdue": overdue, "due_soon": soon, "later": later, "lectures_without_plan": unplanned,
            "summary": f"{len(overdue)} overdue, {len(soon)} due within 7 days, {len(unplanned)} lecture(s) in the next week without a plan."}
