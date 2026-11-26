"""Phase 3: generate (draft -> professor approves), submit, grade."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from coprof import llm
from coprof.models import Assessment, Course, Submission
from coprof.rag import grounding as G
from coprof.rag import retriever
from coprof.services import prompts


def generate(db: Session, course: Course, *, title: str, topics: list[str], mcq: int = 5, short: int = 2, long: int = 1,
             difficulty_mix: dict | None = None, kind: str = "quiz") -> Assessment:
    mix = difficulty_mix or {"easy": 0.3, "medium": 0.5, "hard": 0.2}
    blocks, window_all, n = [], {}, 0
    for t in topics:
        hits = retriever.search(db, course.id, t, k=8)
        w = {f"S{n + i}": h for i, h in enumerate(hits, 1)}
        n += len(hits)
        window_all.update(w)
        blocks.append({"topic": t, "passages": G.payload_passages(w)})
    payload = {"counts": {"mcq": mcq, "short": short, "long": long}, "difficulty_mix": mix, "topic_blocks": blocks}
    ctx = "\n\n".join(f"### Topic: {b['topic']}\n" + G.render_context({p['tag']: window_all[p['tag']] for p in b['passages']}) for b in blocks)
    out = llm.generate("assessment", prompts.SYSTEM, prompts.assessment(payload, ctx), payload, 0.5)
    out, _ = G.enforce(out, window_all)
    items = []
    for i, it in enumerate(out["items"], 1):
        it["id"] = i
        if it["type"] == "mcq" and it.get("answer", "")[:1].upper() not in "ABCD":
            continue
        if it["type"] in ("short", "long") and not it.get("rubric"):
            it["rubric"] = [{"criterion": "Correctness and completeness", "points": it["marks"]}]
        items.append(it)
    for i, it in enumerate(items, 1):
        it["id"] = i
    a = Assessment(course_id=course.id, title=title, kind=kind, status="draft", spec={"topics": topics, "counts": payload["counts"], "mix": mix},
                   items=items, total_marks=int(sum(it["marks"] for it in items)))
    db.add(a)
    db.commit()
    db.refresh(a)
    return a


def update_items(db: Session, a: Assessment, items: list[dict], title: str | None = None) -> Assessment:
    for i, it in enumerate(items, 1):
        it["id"] = i
    a.items, a.total_marks = items, int(sum(float(x.get("marks", 1)) for x in items))
    if title:
        a.title = title
    a.status = "draft"  # any edit requires re-approval
    db.commit()
    return a


def grade_item(item: dict, answer: str) -> dict:
    payload = {"item": {k: item.get(k) for k in ("type", "question", "answer", "rubric", "keywords", "marks", "explanation")}, "answer": answer}
    if item["type"] == "mcq":
        from coprof.llm.offline import grade  # deterministic, never needs a model
        out = grade(payload)
    else:
        out = llm.generate("grade", prompts.SYSTEM, prompts.grade(payload), payload, 0.0)
    out["score"] = max(0.0, min(float(out["score"]), float(item.get("marks", 1))))
    return out


def submit(db: Session, a: Assessment, student_ref: str, answers: dict[str, str]) -> Submission:
    result, total = {}, 0.0
    for it in a.items:
        g = grade_item(it, answers.get(str(it["id"]), ""))
        result[str(it["id"])] = {**g, "topic": it.get("topic", ""), "type": it["type"], "max": float(it.get("marks", 1)), "reviewed": False}
        total += g["score"]
    s = Submission(assessment_id=a.id, student_ref=student_ref, answers=answers, result=result, score=total, max_score=float(a.total_marks), graded=True)
    db.add(s)
    db.commit()
    db.refresh(s)
    return s


def override(db: Session, s: Submission, item_id: str, score: float, comment: str | None) -> Submission:
    r = dict(s.result)
    if item_id not in r:
        raise ValueError("No such item")
    r[item_id] = {**r[item_id], "score": max(0.0, min(score, r[item_id]["max"])), "reviewed": True,
                  **({"feedback": comment} if comment else {})}
    s.result = r
    s.score = sum(x["score"] for x in r.values())
    db.commit()
    return s


def submissions(db: Session, assessment_id: int) -> list[Submission]:
    return list(db.scalars(select(Submission).where(Submission.assessment_id == assessment_id).order_by(Submission.id)))
