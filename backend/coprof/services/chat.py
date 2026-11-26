"""Chat agent.

One model call per turn returns {reply, action, args, grounding}. The action is re-validated through the same
Pydantic argument models and executed by the same service functions the REST API uses, so chat can do nothing the
buttons cannot. The graph is explicit: retrieve -> decide -> validate -> execute -> persist.
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from coprof import llm
from coprof.models import ChatMessage, Course, Lecture, Source
from coprof.rag import grounding as G
from coprof.rag import retriever
from coprof.services import analytics, artifacts, assessments, planner, prompts, resources, schedule, teaching, timeline


class LectureArg(BaseModel):
    lecture_id: int


class DurationArg(LectureArg):
    minutes: int = Field(ge=5, le=300)


class AssessArg(BaseModel):
    topics: list[str] = Field(min_length=1, max_length=8)
    mcq: int = Field(5, ge=0, le=30)
    short: int = Field(2, ge=0, le=15)
    long: int = Field(1, ge=0, le=6)


class RecalArg(BaseModel):
    missed_lecture_ids: list[int] = []
    blocked_dates: list[date] = []
    reason: str = ""
    new_duration: int | None = None
    apply: bool = False


class TaskArg(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    due_date: date
    kind: Literal["task", "quiz", "assignment", "exam"] = "task"


class ResItem(BaseModel):
    type: Literal["book", "paper", "video", "web"]
    title: str = ""
    identifier: str = ""


class ResArg(BaseModel):
    items: list[ResItem] = Field(min_length=1, max_length=6)


class NoArg(BaseModel):
    pass


ARGS = {"generate_plan": LectureArg, "generate_support": LectureArg, "generate_trail": LectureArg, "set_duration": DurationArg,
        "generate_assessment": AssessArg, "recalibrate": RecalArg, "add_task": TaskArg, "insights": NoArg, "show_timeline": NoArg,
        "recommend_resources": ResArg, "none": NoArg}


def _lecture(db: Session, course: Course, lid: int) -> Lecture:
    l = db.get(Lecture, lid)
    if l is None or l.course_id != course.id:
        raise ValueError("That lecture is not in this course.")
    return l


def execute(db: Session, course: Course, action: str, a: BaseModel, pending: dict | None) -> dict:
    if action == "generate_plan":
        art = planner.generate_plan(db, course, _lecture(db, course, a.lecture_id))
        return {"type": "plan", "lecture_id": a.lecture_id, "version": art.version}
    if action == "generate_support":
        art = teaching.generate_support(db, course, _lecture(db, course, a.lecture_id))
        return {"type": "support", "lecture_id": a.lecture_id, "version": art.version}
    if action == "generate_trail":
        art = teaching.generate_trail(db, course, _lecture(db, course, a.lecture_id))
        return {"type": "trail", "lecture_id": a.lecture_id, "version": art.version}
    if action == "set_duration":
        l = _lecture(db, course, a.lecture_id)
        l.duration_min = a.minutes
        db.commit()
        p = artifacts.latest(db, l.id, "plan")
        v = None
        if p:
            v = artifacts.save(db, course_id=course.id, lecture_id=l.id, kind="plan", content=planner.refit(p.content, a.minutes), model=p.model, origin="edit", retrieved=p.retrieved).version
        return {"type": "plan", "lecture_id": l.id, "version": v}
    if action == "generate_assessment":
        asm = assessments.generate(db, course, title="Quiz: " + ", ".join(a.topics)[:80], topics=a.topics, mcq=a.mcq, short=a.short, long=a.long)
        return {"type": "assessment", "assessment_id": asm.id, "items": len(asm.items)}
    if action == "recalibrate":
        # Applying is only allowed against a preview the professor has already seen.
        if a.apply and not pending:
            return {"type": "none", "note": "There is no previewed schedule change to apply."}
        args = pending if (a.apply and pending) else a.model_dump(mode="json")
        args["apply"] = bool(a.apply and pending)
        res = schedule.recalibrate(db, course, missed_lecture_ids=args.get("missed_lecture_ids"), blocked_dates=[str(d) for d in args.get("blocked_dates", [])],
                                   reason=args.get("reason", ""), new_duration=args.get("new_duration"), apply=args["apply"])
        res["type"] = "schedule"
        res["pending"] = None if res["applied"] else {**args, "apply": True}
        return res
    if action == "add_task":
        t = timeline.add_task(db, course, title=a.title, due=a.due_date, kind=a.kind)
        return {"type": "task", "task_id": t.id}
    if action == "insights":
        return {"type": "insights", **{k: v for k, v in analytics.insights(db, course)["narrative"].items()}}
    if action == "show_timeline":
        return {"type": "timeline", **timeline.reminders(db, course)}
    if action == "recommend_resources":
        added, rejected = [], []
        for it in a.items:
            try:
                v = resources.verify(it.type, it.identifier, it.title)
                db.add(Source(course_id=course.id, kind="external", title=v["title"], authors=v["authors"], year=v["year"], url=v["url"],
                              resource_type=it.type, verified=True, approval="pending", status="indexed"))
                added.append(v["title"])
            except resources.Unverified as exc:
                rejected.append({"title": it.title or it.identifier, "why": str(exc)})
        db.commit()
        return {"type": "resources", "added": added, "rejected": rejected}
    return {"type": "none"}


def turn(db: Session, course: Course, message: str, focus_lecture_id: int | None = None) -> dict:
    history = list(reversed(list(db.scalars(select(ChatMessage).where(ChatMessage.course_id == course.id).order_by(ChatMessage.id.desc()).limit(10)))))
    # the most recent schedule action decides: a preview leaves something to apply, an applied change leaves nothing
    last_sched = next((m for m in reversed(history) if m.role == "assistant" and m.meta.get("action") == "recalibrate"), None)
    pending = last_sched.meta.get("pending") if last_sched else None
    lectures = list(db.scalars(select(Lecture).where(Lecture.course_id == course.id).order_by(Lecture.seq_no)))
    focus = next((l for l in lectures if l.id == focus_lecture_id), None)
    ldict = lambda l: {"id": l.id, "seq_no": l.seq_no, "topic": l.topic, "duration_min": l.duration_min, "status": l.status,
                       "date": l.scheduled_date.isoformat() if l.scheduled_date else None}

    hits = retriever.search(db, course.id, message, k=6)
    window = G.build_window(hits)
    payload = {"message": message, "today": date.today().isoformat(), "course": {"title": course.title, "level": course.student_level},
               "lectures": [ldict(l) for l in lectures], "focus_lecture": ldict(focus) if focus else None,
               "history": [{"role": m.role, "content": m.content[:300]} for m in history], "pending_recalibration": pending,
               "passages": G.payload_passages(window)}
    out = llm.generate("chat", prompts.SYSTEM, prompts.chat(payload, G.render_context(window)), payload, 0.2)
    out, _ = G.enforce(out, window)

    action, reply, result, error = out.get("action", "none"), out["reply"], None, None
    if action not in ARGS:
        action, error = "none", f"I tried an unsupported action ('{action}')."
    else:
        try:
            args = ARGS[action].model_validate(out.get("args", {}))
            result = execute(db, course, action, args, pending) if action != "none" else None
        except (ValidationError, ValueError, schedule.ScheduleError, planner_errors()) as exc:
            error = f"I could not do that: {_nice(exc)}. Nothing was changed."
            action, result = "none", None
    if error:
        reply = error
    elif result and result.get("type") == "none" and result.get("note"):
        reply = result["note"]
    elif action == "recalibrate" and result and result.get("applied") is False:
        reply += f" {result['summary']} Say 'apply' to commit."
    cites = G.citations_for(db, out.get("grounding", []))
    meta = {"citations": cites, "action": action, "result": result}
    if result and result.get("pending"):
        meta["pending"] = result["pending"]
    db.add(ChatMessage(course_id=course.id, role="user", content=message))
    db.add(ChatMessage(course_id=course.id, role="assistant", content=reply, meta=_json_safe(meta)))
    db.commit()
    return {"reply": reply, "action": action, "result": _json_safe(result), "citations": list(cites.values()), "clarification": out.get("clarification", "")}


def planner_errors():
    return (KeyError, TypeError)


def _nice(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:3])
    return str(exc)


def _json_safe(o):
    import json

    return json.loads(json.dumps(o, default=str)) if o is not None else None
