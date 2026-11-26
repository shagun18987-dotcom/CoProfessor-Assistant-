"""Seed the demo: a professor account, three courses with indexed material, lectures, plans, a graded cohort,
feedback and a timeline. Idempotent; use --reset to wipe and rebuild.

  python scripts/seed_demo.py [--reset] [--students 48]
"""
from __future__ import annotations

import argparse
import random
import shutil
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

DEMO_EMAIL, DEMO_PASSWORD = "prof@demo.edu", "demo1234"
WEAK = {"os": "Deadlocks", "ml": "Overfitting and Regularization", "dsa": "Hashing"}


def step(msg: str) -> None:
    print(f"[seed] {msg}", flush=True)


def main(reset: bool, n_students: int) -> None:
    from sqlalchemy import select

    from coprof.config import get_settings
    from coprof.db import Base, SessionLocal, engine, init_db
    from coprof.models import Course, Feedback, Lecture, Source, User
    from coprof.rag.ingest import ingest_source
    from coprof.security import hash_password
    from coprof.services import assessments, chat, planner, schedule, teaching, timeline

    import generate_synthetic_data as gen
    from knowledge_base import COURSES
    from synth_cohort import feedback_for, student_answers

    s = get_settings()
    syn = s.data_dir / "synthetic"
    if reset:
        step("reset: dropping tables and uploads")
        from coprof.rag.vectorstore import reset_store
        Base.metadata.drop_all(engine)
        shutil.rmtree(s.upload_dir, ignore_errors=True)
        s.upload_dir.mkdir(parents=True, exist_ok=True)
        reset_store()
    init_db()
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == DEMO_EMAIL)):
            step("demo data already present (use --reset to rebuild)")
            return
    if not (syn / "manifest.json").exists():
        step("generating synthetic course material")
        gen.main(syn)

    rng = random.Random(2026)
    today = date.today()
    t0 = time.time()
    with SessionLocal() as db:
        user = User(email=DEMO_EMAIL, name="Prof. Demo", password_hash=hash_password(DEMO_PASSWORD))
        db.add(user)
        db.commit()

        for ci, c in enumerate(COURSES, 1):
            step(f"course {ci}/{len(COURSES)}: {c['title']}")
            start = today - timedelta(days=14)
            start -= timedelta(days=start.weekday())  # Monday
            course = Course(owner_id=user.id, title=c["title"], code=c["code"], student_level=c["level"], objectives=c["objectives"],
                            description=f"Synthetic demo course ({c['code']}).", total_lectures=len(c["topics"]) + 1, lecture_minutes=c["minutes"],
                            start_date=start, end_date=start + timedelta(weeks=16), class_weekdays=c["weekdays"],
                            blocked_dates=[{"date": (start + timedelta(weeks=5, days=c["weekdays"][0])).isoformat(), "reason": "Institute holiday"}])
            db.add(course)
            db.commit()

            # --- material -------------------------------------------------
            for fn in (syn / c["key"]).iterdir():
                if fn.name == "eval_qa.json":
                    continue
                dest = s.upload_dir / f"seed_{c['key']}_{fn.name}"
                shutil.copy(fn, dest)
                title = c["book"]["title"] if fn.suffix == ".pdf" else f"{c['title']} - {fn.stem}"
                src = Source(course_id=course.id, kind="upload", title=title, authors=c["book"]["authors"] if fn.suffix == ".pdf" else "",
                             year=c["book"]["year"] if fn.suffix == ".pdf" else None, filename=fn.name, path=str(dest),
                             sha256=f"seed-{c['key']}-{fn.name}", approval="approved", status="pending")
                db.add(src)
                db.commit()
                n = ingest_source(db, src.id)
                step(f"  indexed {fn.name}: {n} passages")

            # --- lectures + calendar --------------------------------------
            topics = [t["title"] for t in c["topics"]] + ["Revision and problem solving"]
            for i, topic in enumerate(topics, 1):
                db.add(Lecture(course_id=course.id, seq_no=i, topic=topic, duration_min=c["minutes"],
                               notes="Pitch for first-time learners; include one worked example." if i == 1 else ""))
            db.commit()
            lectures = list(db.scalars(select(Lecture).where(Lecture.course_id == course.id).order_by(Lecture.seq_no)))
            past = schedule.class_days(course, start, None, set(), 2)
            for l, d in zip(lectures[:2], past):
                l.status, l.scheduled_date = "delivered", d
            db.commit()
            schedule.recalibrate(db, course, apply=True)

            # --- AI artifacts ---------------------------------------------
            for l in lectures[:4]:
                planner.generate_plan(db, course, l)
            for l in lectures[:2]:
                teaching.generate_support(db, course, l)
            teaching.generate_trail(db, course, lectures[0])
            step("  plans, teaching support and trail generated")

            # --- assessment + synthetic cohort ----------------------------
            asm = assessments.generate(db, course, title=f"Midterm quiz - {c['title']}", topics=[t["title"] for t in c["topics"]], mcq=10, short=3, long=1)
            asm.status = "approved"
            db.commit()
            for k in range(n_students):
                ability = rng.gauss(0.1, 0.9)
                ans = student_answers(asm.items, ability, WEAK[c["key"]], rng)
                assessments.submit(db, asm, f"S2026-{k + 1:03d}", ans)
            step(f"  quiz with {len(asm.items)} items graded for {n_students} synthetic students")

            for l in lectures[:2]:
                weak = l.topic == WEAK[c["key"]]
                for _ in range(n_students // 2):
                    r, cm = feedback_for(l.topic, weak, rng)
                    db.add(Feedback(course_id=course.id, lecture_id=l.id, student_ref=f"S2026-{rng.randint(1, n_students):03d}", rating=r, comment=cm))
            # weak-topic lecture may be later than the delivered ones: add feedback for it too (post-hoc survey)
            weak_l = next((l for l in lectures if l.topic == WEAK[c["key"]]), None)
            if weak_l and weak_l.status != "delivered":
                for _ in range(n_students // 3):
                    r, cm = feedback_for(weak_l.topic, True, rng)
                    db.add(Feedback(course_id=course.id, lecture_id=weak_l.id, student_ref="", rating=r, comment=cm))
            db.commit()

            # --- timeline -------------------------------------------------
            timeline.add_task(db, course, title=f"Quiz 1 - {topics[0]}", due=today + timedelta(days=9), kind="quiz")
            timeline.add_task(db, course, title="Assignment 1", due=today + timedelta(days=18), kind="assignment")
            timeline.add_task(db, course, title="Mid-semester exam", due=today + timedelta(days=45), kind="exam")
            timeline.sync_lecture_tasks(db, course)

            if c["key"] == "os":
                for msg in ("What is a deadlock?", "Which lecture should students find hardest, and what do the results say?"):
                    chat.turn(db, course, msg, None)
    step(f"done in {time.time() - t0:.0f}s - login {DEMO_EMAIL} / {DEMO_PASSWORD}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--students", type=int, default=48)
    a = ap.parse_args()
    main(a.reset, a.students)
