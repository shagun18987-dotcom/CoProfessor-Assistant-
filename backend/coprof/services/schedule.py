"""Phase 5a: deterministic schedule re-calibration (no model call). Preview first, apply second."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from coprof.config import get_settings
from coprof.models import Artifact, Course, Lecture
from coprof.services import artifacts
from coprof.services.planner import refit

MAX_MERGED = 3


class ScheduleError(ValueError):
    pass


def class_days(course: Course, start: date, end: date | None, blocked: set[date], need: int) -> list[date]:
    days, d = [], start
    limit = end or (start + timedelta(days=730))
    while d <= limit and (end is not None or len(days) < need):
        if d.weekday() in course.class_weekdays and d not in blocked:
            days.append(d)
        d += timedelta(days=1)
    return days


def recalibrate(db: Session, course: Course, *, missed_lecture_ids: list[int] | None = None, blocked_dates: list[str] | None = None,
                reason: str = "", new_duration: int | None = None, apply: bool = False) -> dict:
    if not course.class_weekdays or not course.start_date:
        raise ScheduleError("Set the class weekdays and the course start date first (Schedule tab).")
    if new_duration is not None and not 5 <= new_duration <= 300:
        raise ScheduleError("Class length must be between 5 and 300 minutes.")
    lectures = list(db.scalars(select(Lecture).where(Lecture.course_id == course.id).order_by(Lecture.seq_no)))
    by_id = {l.id: l for l in lectures}
    missed = set(missed_lecture_ids or [])
    for i in missed:
        if i not in by_id:
            raise ScheduleError(f"Lecture {i} is not in this course.")

    new_blocked = {date.fromisoformat(d) for d in (blocked_dates or [])}
    blocked = {date.fromisoformat(b["date"]) for b in course.blocked_dates} | new_blocked

    # working copies so a preview never touches the database
    st = {l.id: {"status": "planned" if l.id in missed else l.status, "topic": l.topic, "merged": list(l.merged_topics or []),
                 "duration": l.duration_min, "date": l.scheduled_date} for l in lectures}
    delivered = [l for l in lectures if st[l.id]["status"] == "delivered"]
    last = max((l.scheduled_date for l in delivered if l.scheduled_date), default=None)
    start = max(course.start_date, last + timedelta(days=1)) if last else course.start_date

    pending = [l for l in lectures if st[l.id]["status"] == "planned"]
    if new_duration:
        for l in pending:
            st[l.id]["duration"] = new_duration
    slots = class_days(course, start, course.end_date, blocked, len(pending))
    merges: list[dict] = []
    warnings: list[str] = []

    while len(pending) > len(slots):
        best = None  # merge the adjacent pair holding the least material
        for a, b in zip(pending, pending[1:]):
            n = len(st[a.id]["merged"] or [a.topic]) + len(st[b.id]["merged"] or [b.topic])
            if n <= MAX_MERGED and (best is None or n < best[0]):
                best = (n, a, b)
        if best is None:
            warnings.append(f"{len(pending) - len(slots)} lecture(s) cannot fit before {course.end_date}; extend the end date or add class days.")
            break
        _, a, b = best
        ta = st[a.id]["merged"] or [st[a.id]["topic"]]
        tb = st[b.id]["merged"] or [st[b.id]["topic"]]
        st[a.id]["merged"] = ta + tb
        st[a.id]["topic"] = " + ".join(ta + tb)
        st[b.id]["status"], st[b.id]["date"] = "merged", None
        merges.append({"into": a.id, "absorbed": b.id, "topics": ta + tb})
        pending.remove(b)

    for l, d in zip(pending, slots):
        st[l.id]["date"] = d
    for l in pending[len(slots):]:
        st[l.id]["date"] = None
    spare = [d.isoformat() for d in slots[len(pending):]]

    changes = []
    for l in lectures:
        s = st[l.id]
        if (s["date"], s["status"], s["duration"], s["topic"]) != (l.scheduled_date, l.status, l.duration_min, l.topic):
            changes.append({"lecture_id": l.id, "seq_no": l.seq_no, "topic": s["topic"], "old_date": l.scheduled_date.isoformat() if l.scheduled_date else None,
                            "new_date": s["date"].isoformat() if s["date"] else None, "old_duration": l.duration_min, "new_duration": s["duration"],
                            "status": s["status"], "old_status": l.status})
    result = {"applied": False, "changes": changes, "merges": merges, "spare_dates": spare, "warnings": warnings,
              "summary": f"{len(changes)} lecture(s) change, {len(merges)} merge(s), {len(spare)} spare class day(s)."}
    if not apply:
        return result

    for l in lectures:
        s = st[l.id]
        dur_changed = s["duration"] != l.duration_min
        l.scheduled_date, l.status, l.duration_min, l.topic, l.merged_topics = s["date"], s["status"], s["duration"], s["topic"], s["merged"]
        if dur_changed and l.status == "planned":
            p = artifacts.latest(db, l.id, "plan")
            if p:
                artifacts.save(db, course_id=course.id, lecture_id=l.id, kind="plan", content=refit(p.content, s["duration"]),
                               model=p.model, origin="recalibrate", retrieved=p.retrieved)
    for m in merges:  # combine plans of merged lectures into the absorbing lecture
        pa, pb = artifacts.latest(db, m["into"], "plan"), artifacts.latest(db, m["absorbed"], "plan")
        if pa and pb:
            content = {**pa.content, "segments": pa.content["segments"] + [x for x in pb.content["segments"] if x["kind"] not in ("recap", "summary")]}
            content["topic"] = by_id[m["into"]].topic
            artifacts.save(db, course_id=course.id, lecture_id=m["into"], kind="plan", content=refit(content, by_id[m["into"]].duration_min),
                           model=pa.model, origin="recalibrate", retrieved=list({*pa.retrieved, *pb.retrieved}))
    merged_blocks = list(course.blocked_dates or [])
    have = {b["date"] for b in merged_blocks}
    for d in sorted(new_blocked):
        if d.isoformat() not in have:
            merged_blocks.append({"date": d.isoformat(), "reason": reason or "blocked"})
    course.blocked_dates = merged_blocks
    if new_duration:
        course.lecture_minutes = new_duration
    db.commit()
    result["applied"] = True
    return result


def assign_initial_dates(db: Session, course: Course) -> None:
    """Give every unscheduled planned lecture a class date (called after bulk-creating lectures)."""
    if course.class_weekdays and course.start_date:
        recalibrate(db, course, apply=True)
