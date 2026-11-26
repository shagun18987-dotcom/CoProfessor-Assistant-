from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from coprof import llm
from coprof.db import get_db
from coprof.models import Assessment, Course, Submission, User
from coprof.ratelimit import llm_limit
from coprof.rag import grounding as G
from coprof.schemas import AssessIn, AssessPatch, OverrideIn, SubmitIn
from coprof.security import current_user, owned_course
from coprof.services import assessments as svc

router = APIRouter(prefix="/api", tags=["assessments"])


def out(a: Assessment, db: Session, with_key: bool = True) -> dict:
    ids = G.collect_chunk_ids(a.items)
    items = a.items if with_key else [{k: v for k, v in it.items() if k not in ("answer", "explanation", "rubric", "keywords", "grounding")} for it in a.items]
    return {"id": a.id, "course_id": a.course_id, "title": a.title, "kind": a.kind, "status": a.status, "spec": a.spec, "total_marks": a.total_marks,
            "items": items, "citations": G.citations_for(db, ids) if with_key else {}}


def _own(aid: int, user: User, db: Session) -> Assessment:
    a = db.get(Assessment, aid)
    c = db.get(Course, a.course_id) if a else None
    if a is None or c is None or c.owner_id != user.id:
        raise HTTPException(404, "Assessment not found")
    return a


@router.post("/courses/{course_id}/assessments", status_code=201, dependencies=[Depends(llm_limit)])
def generate(body: AssessIn, c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    if body.mcq + body.short + body.long == 0:
        raise HTTPException(422, "Ask for at least one question")
    try:
        a = svc.generate(db, c, title=body.title or "Quiz: " + ", ".join(body.topics)[:80], topics=body.topics, mcq=body.mcq, short=body.short,
                         long=body.long, difficulty_mix={"easy": body.easy, "medium": body.medium, "hard": body.hard}, kind=body.kind)
    except llm.LLMError as e:
        raise HTTPException(503, str(e)) from e
    if not a.items:
        raise HTTPException(422, "No questions could be generated from your material for these topics - upload more material or broaden the topics.")
    return out(a, db)


@router.get("/courses/{course_id}/assessments")
def list_(c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    return [{"id": a.id, "title": a.title, "kind": a.kind, "status": a.status, "total_marks": a.total_marks, "n_items": len(a.items),
             "n_submissions": len(svc.submissions(db, a.id))} for a in db.scalars(select(Assessment).where(Assessment.course_id == c.id).order_by(Assessment.id.desc()))]


@router.get("/assessments/{aid}")
def get(aid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return out(_own(aid, user, db), db)


@router.patch("/assessments/{aid}")
def patch(aid: int, body: AssessPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own(aid, user, db)
    if body.items is not None:
        svc.update_items(db, a, body.items, body.title)
    elif body.title:
        a.title = body.title
    if body.status:
        a.status = body.status  # approving after the professor reviewed / edited
    db.commit()
    return out(a, db)


@router.delete("/assessments/{aid}", status_code=204)
def delete(aid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(_own(aid, user, db))
    db.commit()


@router.get("/assessments/{aid}/student-view")
def student_view(aid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return out(_own(aid, user, db), db, with_key=False)


@router.post("/assessments/{aid}/submissions", status_code=201)
def submit(aid: int, body: SubmitIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own(aid, user, db)
    if a.status != "approved":
        raise HTTPException(409, "Approve the assessment before collecting submissions")
    try:
        s = svc.submit(db, a, body.student_ref, body.answers)
    except llm.LLMError as e:
        raise HTTPException(503, str(e)) from e
    return sub_out(s)


def sub_out(s: Submission) -> dict:
    return {"id": s.id, "assessment_id": s.assessment_id, "student_ref": s.student_ref, "score": s.score, "max_score": s.max_score,
            "result": s.result, "answers": s.answers, "created_at": s.created_at}


@router.get("/assessments/{aid}/submissions")
def submissions(aid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [sub_out(s) for s in svc.submissions(db, _own(aid, user, db).id)]


@router.patch("/submissions/{sid}")
def override(sid: int, body: OverrideIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(Submission, sid)
    if s is None:
        raise HTTPException(404, "Submission not found")
    _own(s.assessment_id, user, db)
    try:
        return sub_out(svc.override(db, s, body.item_id, body.score, body.comment))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
