from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from coprof import llm
from coprof.db import get_db
from coprof.models import ChatMessage, Course
from coprof.ratelimit import llm_limit
from coprof.schemas import ChatIn
from coprof.security import owned_course
from coprof.services import chat as svc

router = APIRouter(prefix="/api/courses/{course_id}/chat", tags=["chat"])


@router.post("", dependencies=[Depends(llm_limit)])
def send(body: ChatIn, c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    try:
        return svc.turn(db, c, body.message, body.lecture_id)
    except llm.QuotaExceeded as e:
        raise HTTPException(429, str(e)) from e
    except llm.LLMError as e:
        raise HTTPException(503, str(e)) from e


@router.get("")
def history(c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    rows = db.scalars(select(ChatMessage).where(ChatMessage.course_id == c.id).order_by(ChatMessage.id.desc()).limit(60))
    return [{"id": m.id, "role": m.role, "content": m.content, "citations": list((m.meta.get("citations") or {}).values()),
             "action": m.meta.get("action"), "result": m.meta.get("result")} for m in reversed(list(rows))]


@router.delete("", status_code=204)
def clear(c: Course = Depends(owned_course), db: Session = Depends(get_db)):
    db.execute(delete(ChatMessage).where(ChatMessage.course_id == c.id))
    db.commit()
