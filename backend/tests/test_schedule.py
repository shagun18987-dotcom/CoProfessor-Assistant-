from datetime import date

import pytest

from coprof.db import SessionLocal
from coprof.models import Course, Lecture
from coprof.services import schedule


@pytest.fixture
def sched_course(client, auth):
    with SessionLocal() as db:
        from coprof.models import User
        uid = db.query(User).order_by(User.id.desc()).first().id
        c = Course(owner_id=uid, title="S", start_date=date(2027, 1, 4), end_date=date(2027, 3, 1), class_weekdays=[0, 2], lecture_minutes=60)
        db.add(c); db.commit()
        for i in range(1, 7):
            db.add(Lecture(course_id=c.id, seq_no=i, topic=f"T{i}", duration_min=60))
        db.commit()
        yield db, c


def dates(db, c):
    return [(l.seq_no, l.scheduled_date.isoformat() if l.scheduled_date else None, l.status) for l in db.query(Lecture).filter_by(course_id=c.id).order_by(Lecture.seq_no)]


def test_initial_assignment_follows_class_days(sched_course):
    db, c = sched_course
    schedule.recalibrate(db, c, apply=True)
    d = dates(db, c)
    assert d[0][1] == "2027-01-04" and d[1][1] == "2027-01-06" and d[2][1] == "2027-01-11"


def test_preview_changes_nothing_apply_does(sched_course):
    db, c = sched_course
    schedule.recalibrate(db, c, apply=True)
    before = dates(db, c)
    r = schedule.recalibrate(db, c, blocked_dates=["2027-01-11"], apply=False)
    assert r["changes"] and not r["applied"] and dates(db, c) == before
    schedule.recalibrate(db, c, blocked_dates=["2027-01-11"], apply=True)
    assert dates(db, c) != before and all(x[1] != "2027-01-11" for x in dates(db, c))


def test_delivered_never_move_and_missed_requeues(sched_course):
    db, c = sched_course
    schedule.recalibrate(db, c, apply=True)
    ls = db.query(Lecture).filter_by(course_id=c.id).order_by(Lecture.seq_no).all()
    ls[0].status = "delivered"; ls[1].status = "delivered"; db.commit()
    first = (ls[0].scheduled_date, ls[1].scheduled_date)
    schedule.recalibrate(db, c, missed_lecture_ids=[ls[1].id], apply=True)
    db.refresh(ls[0]); db.refresh(ls[1])
    assert ls[0].scheduled_date == first[0] and ls[0].status == "delivered"
    assert ls[1].status == "planned" and ls[1].scheduled_date > first[0]
    assert [l.seq_no for l in sorted((l for l in ls if l.status == "planned"), key=lambda l: l.scheduled_date)] == [2, 3, 4, 5, 6]


def test_overflow_merges_least_material_and_reports(sched_course):
    db, c = sched_course
    c.end_date = date(2027, 1, 18)  # only 5 class days (Jan 4,6,11,13,18) hold 6 lectures
    db.commit()
    r = schedule.recalibrate(db, c, apply=True)
    assert len(r["merges"]) == 1
    planned = [l for l in db.query(Lecture).filter_by(course_id=c.id) if l.status == "planned"]
    assert len(planned) == 5 and any("+" in l.topic for l in planned)


def test_requires_calendar(client, auth):
    with SessionLocal() as db:
        from coprof.models import User
        uid = db.query(User).order_by(User.id.desc()).first().id
        c = Course(owner_id=uid, title="no cal"); db.add(c); db.commit()
        with pytest.raises(schedule.ScheduleError):
            schedule.recalibrate(db, c)
