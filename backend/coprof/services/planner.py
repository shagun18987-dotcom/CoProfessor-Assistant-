"""Phase 1: retrieve -> generate -> enforce grounding -> allocate minutes -> persist (versioned)."""
from __future__ import annotations

import copy

from sqlalchemy import select
from sqlalchemy.orm import Session

from coprof import llm
from coprof.config import get_settings
from coprof.models import Course, Lecture
from coprof.rag import grounding as G
from coprof.rag import retriever
from coprof.services import artifacts, prompts
from coprof.services.timealloc import apportion, fit_weights


def previous_topics(db: Session, lecture: Lecture) -> list[str]:
    return list(db.scalars(select(Lecture.topic).where(Lecture.course_id == lecture.course_id, Lecture.seq_no < lecture.seq_no,
                                                       Lecture.status != "cancelled").order_by(Lecture.seq_no)))


def other_topics(db: Session, lecture: Lecture) -> list[str]:
    return list(db.scalars(select(Lecture.topic).where(Lecture.course_id == lecture.course_id, Lecture.id != lecture.id)))


def _generate(db, task, course: Course, lecture: Lecture, payload_extra: dict, prompt_fn, query_extra: str = ""):
    level = lecture.student_level or course.student_level
    query = f"{lecture.topic}. {lecture.notes} {query_extra}".strip()
    hits = retriever.search(db, course.id, query)
    window = G.build_window(hits)
    payload = {"topic": lecture.topic, "duration_min": lecture.duration_min, "level": level, "objectives": course.objectives,
               "notes": lecture.notes, "previous_topics": previous_topics(db, lecture), "other_topics": other_topics(db, lecture),
               "passages": G.payload_passages(window), **payload_extra}
    ctx = G.render_context(window)
    out = llm.generate(task, prompts.SYSTEM, prompt_fn(payload, ctx), payload)
    out, bad = G.enforce(out, window)
    if bad and get_settings().llm_provider != "offline":  # one corrective retry
        out = llm.generate(task, prompts.SYSTEM, prompt_fn(payload, ctx) + "\n\nYour last answer cited tags that do not exist. Cite only listed tags.", payload, 0.2)
        out, bad = G.enforce(out, window)
    return out, [h.chunk_id for h in hits], bad


def allocate(plan: dict, total: int) -> dict:
    segs = plan["segments"]
    mins, keep = fit_weights([float(s.get("weight", 1)) for s in segs], total, get_settings().min_segment_minutes)
    plan["segments"] = [{**{k: v for k, v in segs[i].items() if k != "weight"}, "minutes": m, "pinned": False}
                        for i, m in zip(keep, mins)]
    renumber(plan)
    plan["duration_min"] = total
    return plan


def renumber(plan: dict) -> None:
    for i, s in enumerate(plan["segments"], 1):
        s["ordinal"] = i
    plan["total_min"] = sum(s["minutes"] for s in plan["segments"])


def generate_plan(db: Session, course: Course, lecture: Lecture):
    out, retrieved, bad = _generate(db, "lecture_plan", course, lecture, {}, prompts.plan)
    out = allocate(out, lecture.duration_min)
    out.update({"topic": lecture.topic, "fabricated_citations_removed": bad})
    return artifacts.save(db, course_id=course.id, lecture_id=lecture.id, kind="plan", content=out, model=llm.engine_name(), retrieved=retrieved)


def refit(plan: dict, total: int) -> dict:
    plan = copy.deepcopy(plan)
    segs = plan["segments"]
    if not segs:
        plan["duration_min"] = total
        return plan
    mins, keep = fit_weights([float(max(s["minutes"], 1)) for s in segs], total, get_settings().min_segment_minutes)
    plan["segments"] = [{**segs[i], "minutes": m, "pinned": False} for i, m in zip(keep, mins)]
    plan["duration_min"] = total
    renumber(plan)
    return plan


def edit_plan(plan: dict, edits: list[dict], drop: list[int], total: int) -> dict:
    """Professor edit. `edits`: [{ordinal, title?, body?, kind?, minutes?}]; minutes pins a segment."""
    plan = copy.deepcopy(plan)
    segs = {s["ordinal"]: s for s in plan["segments"]}
    for o in drop:
        segs.pop(o, None)
    for e in edits:
        s = segs.get(e["ordinal"])
        if s is None:
            raise ValueError(f"No segment {e['ordinal']}")
        for k in ("title", "body", "kind"):
            if e.get(k) is not None:
                s[k] = e[k]
        if e.get("minutes") is not None:
            s["minutes"], s["pinned"] = int(e["minutes"]), True
    items = [segs[k] for k in sorted(segs)]
    if not items:
        raise ValueError("A plan needs at least one segment")
    pinned = sum(s["minutes"] for s in items if s.get("pinned"))
    free = [s for s in items if not s.get("pinned")]
    if free:
        if total - pinned < len(free) * get_settings().min_segment_minutes:
            raise ValueError("Pinned minutes leave too little time for the other segments")
        for s, m in zip(free, apportion([float(max(s["minutes"], 1)) for s in free], total - pinned, get_settings().min_segment_minutes)):
            s["minutes"] = m
    elif pinned != total:
        raise ValueError(f"All segments are pinned and total {pinned} min, not {total}")
    plan["segments"] = items
    renumber(plan)
    return plan
