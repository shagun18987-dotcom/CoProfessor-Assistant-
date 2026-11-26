"""Synthetic students: latent ability + a deliberately weak topic, so the analytics have a real pattern to find."""
from __future__ import annotations

import math
import random

from knowledge_base import FEEDBACK_POOL


def _sig(x: float) -> float:
    return 1 / (1 + math.exp(-x))


DIFF = {"easy": -0.8, "medium": 0.0, "hard": 0.9}


def student_answers(items: list[dict], ability: float, weak_topic: str, rng: random.Random) -> dict[str, str]:
    out = {}
    for it in items:
        adj = -1.4 if it.get("topic") == weak_topic else 0.0
        p = _sig(1.3 * (ability + adj - DIFF.get(it["difficulty"], 0)))
        if it["type"] == "mcq":
            wrong = [c for c in "ABCD"[:len(it["options"])] if c != it["answer"]]
            if rng.random() < p:
                out[str(it["id"])] = it["answer"]
            else:
                out[str(it["id"])] = wrong[0] if rng.random() < 0.6 else rng.choice(wrong)
            continue
        f = max(0.0, min(1.0, p + rng.gauss(0, 0.12)))
        ans = it["answer"]
        sents = [s for s in ans.replace("\n", " ").split(". ") if s]
        if f > 0.75:
            out[str(it["id"])] = "In my own words: " + ans
        elif f > 0.4:
            out[str(it["id"])] = "I think " + ". ".join(sents[: max(1, len(sents) // 2)]).rstrip(".") + "."
        elif f > 0.15:
            out[str(it["id"])] = f"It is something related to {it.get('topic', 'this topic').lower()} that systems use, but I am not sure of the details."
        else:
            out[str(it["id"])] = "I do not remember this."
    return out


def feedback_for(lecture_topic: str, weak: bool, rng: random.Random) -> tuple[int, str]:
    if weak:
        rating = rng.choices([1, 2, 3, 4, 5], [0.06, 0.2, 0.34, 0.28, 0.12])[0]
        pool = rng.choices(["clarity", "pace", "examples", "positive", "slides"], [0.34, 0.24, 0.16, 0.1, 0.16])[0]
    else:
        rating = rng.choices([1, 2, 3, 4, 5], [0.02, 0.05, 0.18, 0.4, 0.35])[0]
        pool = rng.choices(["positive", "examples", "slides", "pace", "clarity"], [0.55, 0.12, 0.13, 0.1, 0.1])[0]
    comment = rng.choice(FEEDBACK_POOL[pool]) if rng.random() < 0.75 else ""
    return rating, comment
