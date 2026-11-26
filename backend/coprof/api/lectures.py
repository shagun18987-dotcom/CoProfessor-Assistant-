from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from coprof import llm
from coprof.db import get_db
from coprof.models import Artifact, Course, Lecture, User
from coprof.ratelimit import llm_limit
from coprof.rag import grounding as G
from coprof.schemas import LectureIn, LecturePatch, PlanEdit
from coprof.security import current_user
from coprof.services import artifacts, planner, schedule, teaching

router = APIRouter(prefix="/api", tags=["lectures"])


def lec_out(l: Lecture, db: Session) -> dict:
    plan = artifacts.latest(db, l.id, "plan")
    return {"id": l.id, "course_id": l.course_id, "seq_no": l.seq_no, "topic": l.topic, "duration_min": l.duration_min,
            "scheduled_date": l.scheduled_date, "notes": l.notes, "student_level": l.student_level, "status": l.status,
            "merged_topics": l.merged_topics, "has_plan": plan is not None,
            "has_support": artifacts.latest(db, l.id, "support") is not None, "has_trail": artifacts.latest(db, l.id, "trail") is not None}


def _own(lecture_id: int, user: User, db: Session) -> tuple[Lecture, Course]:
    l = db.get(Lecture, lecture_id)
    c = db.get(Course, l.course_id) if l else None
    if l is None or c is None or c.owner_id != user.id:
        raise HTTPException(404, "Lecture not found")
    return l, c


def _own_course(course_id: int, user: User, db: Session) -> Course:
    c = db.get(Course, course_id)
    if c is None or c.owner_id != user.id:
        raise HTTPException(404, "Course not found")
    return c


def art_out(a: Artifact | None, db: Session) -> dict | None:
    if a is None:
        return None
    ids = G.collect_chunk_ids(a.content)
    return {"id": a.id, "version": a.version, "model": a.model, "origin": a.origin, "created_at": a.created_at,
            "content": a.content, "citations": G.citations_for(db, ids)}


@router.post("/courses/{course_id}/lectures", status_code=201)
def create(course_id: int, body: LectureIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _own_course(course_id, user, db)
    seq = body.seq_no or ((db.scalar(select(func.max(Lecture.seq_no)).where(Lecture.course_id == c.id)) or 0) + 1)
    l = Lecture(course_id=c.id, seq_no=seq, topic=body.topic, duration_min=body.duration_min or c.lecture_minutes,
                scheduled_date=body.scheduled_date, notes=body.notes, student_level=body.student_level)
    db.add(l)
    db.commit()
    if not l.scheduled_date and c.class_weekdays and c.start_date:
        schedule.assign_initial_dates(db, c)
        db.refresh(l)
    return lec_out(l, db)


@router.get("/courses/{course_id}/lectures")
def list_(course_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _own_course(course_id, user, db)
    return [lec_out(l, db) for l in db.scalars(select(Lecture).where(Lecture.course_id == c.id).order_by(Lecture.seq_no))]


@router.get("/lectures/{lecture_id}")
def get(lecture_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    l, _ = _own(lecture_id, user, db)
    return lec_out(l, db)


@router.patch("/lectures/{lecture_id}")
def patch(lecture_id: int, body: LecturePatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    l, c = _own(lecture_id, user, db)
    data = body.model_dump(exclude_unset=True)
    old_dur = l.duration_min
    for k, v in data.items():
        setattr(l, k, v)
    db.commit()
    if l.duration_min != old_dur:  # keep the stored plan consistent with the class length
        p = artifacts.latest(db, l.id, "plan")
        if p:
            artifacts.save(db, course_id=c.id, lecture_id=l.id, kind="plan", content=planner.refit(p.content, l.duration_min), model=p.model, origin="edit", retrieved=p.retrieved)
    return lec_out(l, db)


@router.delete("/lectures/{lecture_id}", status_code=204)
def delete(lecture_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    l, _ = _own(lecture_id, user, db)
    db.delete(l)
    db.commit()


# ---- plans --------------------------------------------------------------
@router.post("/lectures/{lecture_id}/plan/generate", dependencies=[Depends(llm_limit)])
def gen_plan(lecture_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    l, c = _own(lecture_id, user, db)
    try:
        return art_out(planner.generate_plan(db, c, l), db)
    except llm.LLMError as e:
        raise HTTPException(503 if not isinstance(e, llm.QuotaExceeded) else 429, str(e)) from e


@router.get("/lectures/{lecture_id}/plan")
def get_plan(lecture_id: int, version: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    l, _ = _own(lecture_id, user, db)
    a = artifacts.latest(db, l.id, "plan") if version is None else next((v for v in artifacts.versions(db, l.id, "plan") if v.version == version), None)
    return art_out(a, db)


@router.patch("/lectures/{lecture_id}/plan")
def edit_plan(lecture_id: int, body: PlanEdit, user: User = Depends(current_user), db: Session = Depends(get_db)):
    l, c = _own(lecture_id, user, db)
    p = artifacts.latest(db, l.id, "plan")
    if p is None:
        raise HTTPException(404, "No plan yet - generate one first")
    try:
        content = planner.edit_plan(p.content, [e.model_dump(exclude_unset=True) for e in body.edits], body.drop, l.duration_min)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return art_out(artifacts.save(db, course_id=c.id, lecture_id=l.id, kind="plan", content=content, model=p.model, origin="edit", retrieved=p.retrieved), db)


@router.get("/lectures/{lecture_id}/plan/versions")
def plan_versions(lecture_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    l, _ = _own(lecture_id, user, db)
    return [{"version": v.version, "origin": v.origin, "model": v.model, "created_at": v.created_at, "total_min": v.content.get("total_min")}
            for v in artifacts.versions(db, l.id, "plan")]


# ---- teaching support & trails -----------------------------------------
def _kind_routes(kind: str, generator):
    @router.post(f"/lectures/{{lecture_id}}/{kind}/generate", dependencies=[Depends(llm_limit)], name=f"gen_{kind}")
    def gen(lecture_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
        l, c = _own(lecture_id, user, db)
        try:
            return art_out(generator(db, c, l), db)
        except llm.LLMError as e:
            raise HTTPException(503, str(e)) from e

    @router.get(f"/lectures/{{lecture_id}}/{kind}", name=f"get_{kind}")
    def get_(lecture_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
        l, _ = _own(lecture_id, user, db)
        return art_out(artifacts.latest(db, l.id, "support" if kind == "teaching-support" else kind), db)


_kind_routes("teaching-support", teaching.generate_support)
_kind_routes("trail", teaching.generate_trail)
