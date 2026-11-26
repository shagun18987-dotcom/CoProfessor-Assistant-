"""Phase 4: feedback loop. Deterministic statistics first, narrative second (the model only explains numbers)."""
from __future__ import annotations

import statistics as st
from collections import Counter, defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from coprof import llm
from coprof.models import Assessment, Course, Feedback, Lecture, Submission
from coprof.services import prompts

THEMES = {
    "pace": ["fast", "rushed", "quick", "slow", "pace", "speed"],
    "examples": ["example", "examples", "demo", "illustrat", "case"],
    "clarity": ["confus", "unclear", "clear", "understand", "explain", "hard to follow"],
    "slides/material": ["slide", "notes", "material", "handout", "reading"],
    "engagement": ["boring", "engag", "interactive", "activity", "fun", "interesting"],
    "assessment load": ["assignment", "homework", "quiz", "exam", "workload"],
}


def themes(comments: list[str]) -> list[tuple[str, int]]:
    c: Counter = Counter()
    for t in comments:
        low = t.lower()
        for k, words in THEMES.items():
            if any(w in low for w in words):
                c[k] += 1
    return c.most_common()


def compute(db: Session, course: Course, assessment_id: int | None = None) -> dict:
    q = select(Assessment).where(Assessment.course_id == course.id)
    if assessment_id:
        q = q.where(Assessment.id == assessment_id)
    assessments = list(db.scalars(q))
    items_meta: dict[tuple[int, str], dict] = {}
    subs: list[tuple[Assessment, Submission]] = []
    for a in assessments:
        for it in a.items:
            items_meta[(a.id, str(it["id"]))] = it
        for s in db.scalars(select(Submission).where(Submission.assessment_id == a.id)):
            subs.append((a, s))

    pct = [s.score / s.max_score * 100 for _, s in subs if s.max_score]
    topic_scores: dict[str, list[float]] = defaultdict(list)
    item_scores: dict[tuple[int, str], list[float]] = defaultdict(list)
    distract: dict[tuple[int, str], Counter] = defaultdict(Counter)
    missing: Counter = Counter()
    for a, s in subs:
        for iid, r in s.result.items():
            frac = r["score"] / r["max"] if r["max"] else 0
            topic_scores[r.get("topic") or "General"].append(frac)
            item_scores[(a.id, iid)].append(frac)
            for m in r.get("missing_concepts", []):
                missing[m] += 1
            if r.get("type") == "mcq" and frac == 0 and s.answers.get(iid):
                distract[(a.id, iid)][s.answers[iid].strip().upper()[:1]] += 1

    topics = sorted(({"topic": t, "mean_pct": st.mean(v) * 100, "n": len(v)} for t, v in topic_scores.items()), key=lambda x: x["mean_pct"])

    # classical item analysis: difficulty (p) and upper-lower discrimination (27%)
    ranked = sorted(subs, key=lambda x: x[1].score)
    k = max(1, round(len(ranked) * 0.27))
    low, high = ranked[:k], ranked[-k:]
    items = []
    for key, fr in item_scores.items():
        a_id, iid = key
        it = items_meta[key]
        disc = None
        if len(ranked) >= 8:
            def mean_on(group):
                vals = [s.result[iid]["score"] / s.result[iid]["max"] for a, s in group if a.id == a_id and iid in s.result and s.result[iid]["max"]]
                return st.mean(vals) if vals else 0.0
            disc = mean_on(high) - mean_on(low)
        top_d = distract[key].most_common(1)
        items.append({"assessment_id": a_id, "item_id": int(iid), "question": it["question"], "topic": it.get("topic", ""), "type": it["type"],
                      "p_value": st.mean(fr), "discrimination": disc, "top_distractor": top_d[0][0] if top_d else None, "n": len(fr)})
    items.sort(key=lambda x: x["p_value"])

    fb = list(db.scalars(select(Feedback).where(Feedback.course_id == course.id)))
    lect = {l.id: l for l in db.scalars(select(Lecture).where(Lecture.course_id == course.id))}
    per_lecture = defaultdict(list)
    for f in fb:
        if f.lecture_id in lect:
            per_lecture[f.lecture_id].append(f.rating)
    lecture_ratings = sorted(({"lecture_id": i, "seq_no": lect[i].seq_no, "topic": lect[i].topic, "mean": st.mean(r), "n": len(r)} for i, r in per_lecture.items()), key=lambda x: x["seq_no"])
    th = themes([f.comment for f in fb if f.comment])

    at_risk = [{"student": s.student_ref, "pct": s.score / s.max_score * 100} for _, s in ranked if s.max_score and s.score / s.max_score < 0.4][:15]
    bins = [0] * 5
    for p in pct:
        bins[min(int(p // 20), 4)] += 1

    stats = {
        "n_students": len({s.student_ref for _, s in subs}), "n_submissions": len(subs),
        "class_mean_pct": st.mean(pct) if pct else 0.0, "class_median_pct": st.median(pct) if pct else 0.0,
        "histogram": [{"bucket": f"{i * 20}-{i * 20 + 20}%", "count": c} for i, c in enumerate(bins)],
        "topics": topics, "items": items, "hard_items": [i for i in items if i["p_value"] < 0.5][:5],
        "missing": [m for m, _ in missing.most_common(6)], "at_risk": at_risk,
        "rating_mean": st.mean([f.rating for f in fb]) if fb else None, "n_feedback": len(fb),
        "lecture_ratings": lecture_ratings, "themes": th,
    }
    return stats


def insights(db: Session, course: Course, assessment_id: int | None = None) -> dict:
    stats = compute(db, course, assessment_id)
    payload = {k: stats[k] for k in ("n_students", "class_mean_pct", "topics", "hard_items", "missing", "rating_mean", "themes")}
    narrative = llm.generate("insights", prompts.SYSTEM, prompts.insights(payload), payload, 0.3)
    return {**stats, "narrative": narrative}
