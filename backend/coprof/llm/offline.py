"""Offline extractive engine.

Not a language model. It builds every structured output deterministically from the retrieved passages
(definition mining, key-phrase scoring, pattern matching for examples / misconceptions / applications), so the
whole platform - grounding, versioning, scheduling, grading, analytics - can be demoed and CI-tested with no
API key. Switch LLM_PROVIDER to a hosted model for generative quality; the rest of the stack is unchanged.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from datetime import date

from coprof.rag.embeddings import hashing_embed
from coprof.rag.text import STOP, sentences, stem, stems, tokens

_DET = re.compile(r"^(?:a|an|the|in|on|for|each|every|one|two|these|those|this|that)\s+", re.I)
_DEF = re.compile(r"^(.{3,70}?)\s+(?:is|are|refers to|means|is defined as|are defined as|is called|can be defined as)\s+(.{12,})$", re.I)
_EXAMPLE = re.compile(r"\b(for example|for instance|e\.g\.|such as|consider|example:|suppose|imagine)\b", re.I)
_MISC = re.compile(r"(misconception|common mistake|often (?:confus|mistak|assum)|students (?:often|commonly)|is not the same|contrary to|"
                   r"does not mean|not necessarily|a frequent error|myth)", re.I)
_INDUSTRY = re.compile(r"(industry|industrial|companies|in practice|production|real-world|real world|deployed|used (?:in|by|for)|"
                       r"applications? (?:include|of)|e-commerce|banking|hospital|healthcare|cloud|data centers?|search engines?)", re.I)
_ANALOGY = re.compile(r"(analogy|think of|like a|similar to|imagine|just as|resembles)", re.I)


def _cap(s: str, n: int) -> str:
    s = s.strip()
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def _strip_label(s: str) -> str:
    return re.sub(r"^(?:common misconception|misconception|example|industry(?: application)?|analogy|activity|note|key idea)\s*:\s*", "", s, flags=re.I).strip()


def subject(sentence: str) -> str:
    m = _DEF.match(sentence.strip())
    if m:
        subj = _DET.sub("", m.group(1).strip())
        if 0 < len(subj.split()) <= 6:
            return subj[:1].upper() + subj[1:]
    runs, cur = [], []
    for w in re.findall(r"[A-Za-z][A-Za-z\-']+", sentence):
        if w.lower() in STOP:
            if cur:
                runs.append(cur); cur = []
        else:
            cur.append(w)
    if cur:
        runs.append(cur)
    runs = [r for r in runs if any(len(w) > 3 for w in r)]
    return " ".join(runs[0][:4]).capitalize() if runs else "Key idea"


class P:
    """A sentence with its provenance."""
    def __init__(self, text, tag, page, passage_i):
        self.text, self.tag, self.page, self.i = text, tag, page, passage_i


def _sents(passages: list[dict]) -> list[P]:
    out = []
    for i, p in enumerate(passages):
        for s in sentences(p["text"]):
            if len(s) > 25:
                out.append(P(s, p["tag"], p["page"], i))
    return out


def _defs(ss: list[P]) -> list[tuple[str, P]]:
    seen, out = set(), []
    for s in ss:
        if _MISC.search(s.text) or _EXAMPLE.search(s.text[:30]):
            continue
        m = _DEF.match(s.text)
        if m:
            subj = subject(s.text)
            if subj.lower() not in seen and len(subj.split()) <= 6:
                seen.add(subj.lower()); out.append((subj, s))
    return out


def _g(*tags) -> list[str]:
    return [t for t in dict.fromkeys(tags) if t]


# ---------------------------------------------------------------- lecture plan
def plan(p: dict) -> dict:
    topic, dur, passages = p["topic"], int(p["duration_min"]), p.get("passages", [])
    prev = p.get("previous_topics", [])
    clar = []
    if not p.get("level"):
        clar.append("What is the students' level / prior knowledge? Plans are pitched without it.")
    if not passages:
        clar.append(f"No uploaded material matched '{topic}'. Upload slides, notes or a textbook chapter for a grounded plan.")
        segs = []
        if prev:
            segs.append({"kind": "recap", "title": f"Recap: {prev[-1]}", "body": "Model suggestion: two-minute retrieval practice on the previous lecture.", "weight": 1})
        segs += [{"kind": "concept", "title": f"Core ideas of {topic}", "body": "Model suggestion: define the key terms and give the standard motivating example.", "weight": 3},
                 {"kind": "example", "title": "Worked example", "body": "Model suggestion: walk through one example end to end.", "weight": 2},
                 {"kind": "check", "title": "Comprehension check", "body": "Model suggestion: three-question poll.", "weight": 1},
                 {"kind": "summary", "title": "Summary", "body": "Recap the key terms and preview the next lecture.", "weight": 1}]
        return {"summary": f"Skeleton plan for {topic} (no course material to ground it).", "learning_objectives": [f"Explain the core ideas of {topic}"],
                "prerequisites": prev[-2:], "segments": segs, "misconceptions": [], "clarifications": clar}

    ss = _sents(passages)
    defs = _defs(ss)
    n_concepts = max(2, min(6, round(dur / 14)))
    concepts: list[tuple[str, list[P]]] = []
    used_title = set()
    for subj, s in defs:
        if len(concepts) >= n_concepts:
            break
        body = [x for x in ss if x.i == s.i]
        idx = body.index(s)
        concepts.append((subj, body[idx: idx + 2]))
        used_title.add(subj.lower())
    for i, pas in enumerate(passages):  # top up from passages if few definitions
        if len(concepts) >= n_concepts:
            break
        sl = [x for x in ss if x.i == i][:2]
        if sl and len(sl[0].text) > 50 and not _EXAMPLE.search(sl[0].text[:30]):
            t = subject(sl[0].text)
            if t.lower() not in used_title:
                used_title.add(t.lower()); concepts.append((t, sl))
    concepts.sort(key=lambda c: (c[1][0].page, c[1][0].i))

    segs = []
    if prev:
        segs.append({"kind": "recap", "title": f"Recap: {prev[-1]}", "body": "Model suggestion: two-minute retrieval practice linking the previous lecture to today's topic.", "weight": 1})
    for title, sl in concepts:
        segs.append({"kind": "concept", "title": title, "body": _cap(" ".join(x.text for x in sl), 420),
                     "weight": 3, "grounding": _g(*[x.tag for x in sl])})
    ex = [s for s in ss if _EXAMPLE.search(s.text)]
    cpass = {c[1][0].i for c in concepts}
    ex.sort(key=lambda s: (s.i not in cpass, s.i))  # prefer an example from a passage we are teaching from
    if ex:
        e = ex[0]
        near = next((c[0] for c in concepts if c[1][0].i == e.i), None)
        segs.append({"kind": "example", "title": f"Worked example: {near}" if near else "Worked example", "body": _cap(_strip_label(e.text), 420), "weight": 2, "grounding": _g(e.tag)})
    else:
        segs.append({"kind": "example", "title": f"Worked example on {concepts[0][0]}", "body": "Model suggestion: trace one concrete example end to end.", "weight": 2})
    a, b = concepts[0][0], concepts[min(1, len(concepts) - 1)][0]
    segs.append({"kind": "activity", "title": "Think-pair-share", "body": f"Pairs explain {a}" + (f" and contrast it with {b}" if a != b else "") + ", then share with the class.",
                 "weight": 2, "grounding": _g(concepts[0][1][0].tag)})
    segs.append({"kind": "check", "title": "Quick check", "body": f"Poll: what is {a}? Which statement about {b} is false?", "weight": 1, "grounding": _g(concepts[0][1][0].tag)})
    segs.append({"kind": "summary", "title": "Summary and preview", "body": f"Recap {', '.join(c[0] for c in concepts[:4])}; preview the next lecture.", "weight": 1})

    misc = []
    for s in ss:
        if _MISC.search(s.text) and len(misc) < 4:
            misc.append({"text": _cap(_strip_label(s.text), 300), "grounding": _g(s.tag)})
    objs = [f"Define and explain {concepts[0][0]}"] + [f"Describe {c[0]}" for c in concepts[1:4]] + [f"Apply these ideas to a worked example in {topic}"]
    return {"summary": f"{dur}-minute lecture on {topic}: " + ", ".join(c[0] for c in concepts) + ".",
            "learning_objectives": objs, "prerequisites": prev[-2:], "segments": segs, "misconceptions": misc, "clarifications": clar}


# ---------------------------------------------------------------- teaching support
def support(p: dict) -> dict:
    topic, passages = p["topic"], p.get("passages", [])
    ss = _sents(passages)
    defs = _defs(ss)
    concepts = [d[0] for d in defs[:5]] or [topic]
    ind = []
    for s in ss:
        if _INDUSTRY.search(s.text) and len(ind) < 4:
            clause = re.sub(r"^(?:in (?:industry|practice)|industrially)\s*,?\s*", "", _strip_label(s.text), flags=re.I)
            ind.append({"title": "In practice: " + " ".join(clause.split()[:7]).rstrip(",;") + "...", "body": _cap(_strip_label(s.text), 360), "grounding": _g(s.tag)})
    if not ind:
        ind.append({"title": f"Where {topic} appears in practice", "body": f"Model suggestion: ask students to find a production system that depends on {topic} and report how it is used.", "grounding": []})
    acts = []
    d0 = defs[0] if defs else None
    c0 = concepts[0]
    c1 = concepts[1] if len(concepts) > 1 else concepts[0]
    acts.append({"format": "think-pair-share", "title": f"Explain {c0} to a partner", "instructions": f"Pairs have 2 minutes to explain {c0} without notes, then merge into a shared definition.", "minutes": 5, "grounding": _g(d0[1].tag) if d0 else []})
    acts.append({"format": "poll", "title": f"Predict-then-reveal: {c1}", "instructions": f"Pose a short scenario on {c1}; students vote on the outcome, then reveal and discuss.", "minutes": 5, "grounding": _g(defs[1][1].tag) if len(defs) > 1 else []})
    acts.append({"format": "group", "title": f"Build a concept map of {topic}", "instructions": f"Groups of 4 connect {', '.join(concepts[:4])} on a whiteboard and label each link.", "minutes": 10, "grounding": []})
    if len(concepts) > 1:
        acts.append({"format": "debate", "title": f"{concepts[0]} or {concepts[1]}?", "instructions": "Two sides argue when each approach is preferable, citing a trade-off from the material.", "minutes": 8, "grounding": []})
    tech = [{"title": "Live trace on the board", "body": f"Step through a small instance of {c0} line by line, asking the class to predict each next state.", "grounding": []},
            {"title": "Predict-then-reveal polling", "body": "Poll before revealing each result so misconceptions surface while the class is still engaged.", "grounding": []},
            {"title": "Two-column compare", "body": f"Split the board: {c0} vs {c1}; fill both columns as the lecture progresses.", "grounding": []}]
    alts = []
    for subj, s in defs[:3]:
        analogy = ""
        for x in ss:
            if _ANALOGY.search(x.text) and x.i == s.i:
                analogy = _cap(_strip_label(x.text), 240)
                break
        m = _DEF.match(s.text)
        body = m.group(2) if m else s.text
        alts.append({"concept": subj, "explanation": f"In plain words, {subj.lower()} is {_cap(body.rstrip('.'), 260)}.", "analogy": analogy, "grounding": _g(s.tag)})
    return {"industry_applications": ind, "activities": acts, "presentation_techniques": tech, "alternative_explanations": alts}


# ---------------------------------------------------------------- learning trail
def trail(p: dict) -> dict:
    topic, passages = p["topic"], p.get("passages", [])
    ss = _sents(passages)
    defs = _defs(ss)
    teasers = []
    for subj, s in defs[:3]:
        teasers.append({"question": f"Before class: in your own words, what do you think '{subj}' means, and where might you have met it?", "hint": f"Think about {', '.join(tokens(subj)[:2]) or topic}."})
    if not teasers:
        teasers.append({"question": f"What do you already know about {topic}?", "hint": "Write down two things you are unsure about."})
    kp = [{"text": _cap(s.text, 260), "grounding": _g(s.tag)} for _, s in defs[:5]] or [{"text": f"Review your notes on {topic}.", "grounding": []}]
    summary = f"Today on {topic}: " + " ".join(_cap(s.text, 200) for _, s in defs[:3]) if defs else f"Today we covered {topic}."
    practice = []
    diffs = ["easy", "medium", "hard"]
    for i, (subj, s) in enumerate(defs[:6]):
        q = [f"Define {subj}.", f"Explain {subj} with an example.", f"Why does {subj} matter, and what goes wrong without it?"][i % 3]
        practice.append({"question": q, "answer": _cap(s.text, 300), "difficulty": diffs[i % 3], "grounding": _g(s.tag)})
    conns = []
    mine = set(stems(topic + " " + " ".join(d[0] for d in defs)))
    for t in p.get("other_topics", []):
        ov = mine & set(stems(t))
        if ov:
            conns.append({"topic": t, "relation": f"Shares ideas around '{sorted(ov)[0]}' with this lecture."})
    for t in p.get("previous_topics", [])[-2:]:
        if all(c["topic"] != t for c in conns):
            conns.append({"topic": t, "relation": "Builds directly on this earlier lecture."})
    reading = [{"text": f"{e}", "grounding": []} for e in p.get("external", [])[:3]]
    return {"pre_class_teasers": teasers, "post_class_summary": summary, "key_points": kp, "practice": practice, "connections": conns[:5], "further_reading": reading}


# ---------------------------------------------------------------- assessment generation
def assessment(p: dict) -> dict:
    counts = p["counts"]
    mix = p.get("difficulty_mix", {"easy": 0.3, "medium": 0.5, "hard": 0.2})
    pools = []
    for blk in p["topic_blocks"]:
        ss = _sents(blk["passages"])
        d = [(subj, s, blk["topic"]) for subj, s in _defs(ss)]
        pools.append((blk["topic"], d, ss))
    # interleave definitions across topics so every topic is examined (round-robin)
    queues = [list(d) for _, d, _ in pools]
    all_defs = []
    while any(queues):
        for q in queues:
            if q:
                all_defs.append(q.pop(0))
    items: list[dict] = []

    def diff(i, n):
        r = i / max(n, 1)
        return "easy" if r < mix["easy"] else ("medium" if r < mix["easy"] + mix["medium"] else "hard")

    def take(kind_n: int, offset: int = 0):
        return [all_defs[(offset + k) % len(all_defs)] for k in range(min(kind_n, len(all_defs)))] if all_defs else []

    n_mcq = counts.get("mcq", 0)
    for i, (subj, s, topic) in enumerate(take(n_mcq)):
        m = _DEF.match(s.text)
        correct = _cap(m.group(2).rstrip("."), 170) if m else _cap(s.text, 170)
        distract = []
        for subj2, s2, _ in all_defs:
            if subj2 != subj:
                m2 = _DEF.match(s2.text)
                dtxt = _cap((m2.group(2) if m2 else s2.text).rstrip("."), 170)
                if dtxt != correct and dtxt not in distract and dtxt[:40] != correct[:40]:
                    distract.append(dtxt)
        distract = distract[(i % 2):(i % 2) + 3] if len(distract) > 3 else distract[:3]
        if len(distract) < 2:
            continue
        opts = distract + [correct]
        pos = (i * 3 + 1) % len(opts)
        opts = distract[:pos] + [correct] + distract[pos:]
        items.append({"type": "mcq", "question": f"Which of the following best describes {_DEF.match(s.text).group(1).lower()}?", "options": opts,
                      "answer": "ABCD"[opts.index(correct)], "explanation": _cap(s.text, 260), "difficulty": diff((i * 7) % max(n_mcq, 1), n_mcq),
                      "bloom": "remember" if i % 2 == 0 else "understand", "topic": topic, "marks": 1, "keywords": [],
                      "grounding": _g(s.tag), "rubric": []})
    shorts = take(counts.get("short", 0), offset=len(all_defs) // 2)
    for i, (subj, s, topic) in enumerate(shorts):
        kws = [w for w in dict.fromkeys(tokens(s.text)) if len(w) > 3][:8]
        items.append({"type": "short", "question": [f"Explain {subj.lower()} in two to three sentences.", f"What is {subj.lower()}, and why does it matter?"][i % 2],
                      "options": [], "answer": _cap(s.text, 400), "explanation": "", "difficulty": diff(i, len(shorts)), "bloom": "understand",
                      "topic": topic, "marks": 3, "keywords": kws, "grounding": _g(s.tag),
                      "rubric": [{"criterion": "Correct definition / key idea", "points": 2}, {"criterion": "Clarity and use of terminology", "points": 1}]})
    longs = counts.get("long", 0)
    for i in range(longs):
        topic, d, ss = pools[i % len(pools)]
        if not d:
            continue
        pick = d[:3]
        names = [x[0] for x in pick]
        kws = [w for w in dict.fromkeys(tokens(" ".join(x[1].text for x in pick))) if len(w) > 3][:14]
        items.append({"type": "long", "question": f"Discuss {', '.join(n.lower() for n in names[:-1]) + (' and ' if len(names) > 1 else '') + names[-1].lower()}. Compare them and illustrate with an example.",
                      "options": [], "answer": " ".join(_cap(x[1].text, 220) for x in pick), "explanation": "", "difficulty": "hard", "bloom": "analyze",
                      "topic": topic, "marks": 6, "keywords": kws, "grounding": _g(*[x[1].tag for x in pick]),
                      "rubric": [{"criterion": "Accuracy of each concept", "points": 3}, {"criterion": "Comparison / relationships", "points": 2}, {"criterion": "Example quality", "points": 1}]})
    return {"items": items}


# ---------------------------------------------------------------- grading
def _cos(a: str, b: str) -> float:
    return float(hashing_embed(a, 256) @ hashing_embed(b, 256))


def grade(p: dict) -> dict:
    item, ans = p["item"], (p.get("answer") or "").strip()
    maxm = float(item.get("marks", 1))
    if item["type"] == "mcq":
        ok = ans.strip().upper()[:1] == item["answer"]
        return {"score": maxm if ok else 0.0, "max_score": maxm, "criteria": [], "missing_concepts": [],
                "feedback": "Correct." if ok else f"Incorrect. Correct option is {item['answer']}. {item.get('explanation', '')}"}
    if not ans:
        return {"score": 0.0, "max_score": maxm, "criteria": [{"criterion": r["criterion"], "awarded": 0, "max": r["points"], "comment": "No answer"} for r in item.get("rubric", [])],
                "feedback": "No answer submitted.", "missing_concepts": item.get("keywords", [])[:5]}
    kws = item.get("keywords", [])
    have = set(stems(ans))
    hit = [k for k in kws if stem(k) in have]
    miss = [k for k in kws if stem(k) not in have]
    cov = len(hit) / len(kws) if kws else 0.5
    sim = max(0.0, _cos(ans, item.get("answer", "")))
    frac = min(1.0, 0.65 * cov + 0.35 * min(1.0, sim * 1.6))
    if len(ans.split()) < 4:
        frac *= 0.4
    score = round(frac * maxm * 2) / 2
    crit, left = [], score
    rub = item.get("rubric", [])
    for i, r in enumerate(rub):
        pts = float(r["points"])
        got = min(pts, left) if i < len(rub) - 1 else min(pts, left)
        left -= got
        crit.append({"criterion": r["criterion"], "awarded": got, "max": pts, "comment": "Fully addressed." if got >= pts else ("Partly addressed." if got > 0 else "Not addressed.")})
    fb = f"You covered {len(hit)} of {len(kws)} key ideas." if kws else "Answer reviewed against the model answer."
    if miss:
        fb += " Revisit: " + ", ".join(miss[:5]) + "."
    return {"score": score, "max_score": maxm, "criteria": crit, "feedback": fb, "missing_concepts": miss[:6]}


# ---------------------------------------------------------------- analytics narrative
def insights(p: dict) -> dict:
    topics = p.get("topics", [])
    weak = [t["topic"] for t in topics if t["mean_pct"] < 60][:4]
    bits = []
    if p.get("n_students"):
        bits.append(f"{p['n_students']} students, class average {p.get('class_mean_pct', 0):.0f}%.")
    if weak:
        bits.append("Weakest topics: " + ", ".join(f"{t['topic']} ({t['mean_pct']:.0f}%)" for t in topics if t['topic'] in weak) + ".")
    elif topics:
        bits.append("No topic fell below 60%; the weakest was " + min(topics, key=lambda t: t["mean_pct"])["topic"] + ".")
    if p.get("rating_mean"):
        bits.append(f"Mean lecture rating {p['rating_mean']:.1f}/5.")
    if p.get("themes"):
        bits.append("Feedback themes: " + ", ".join(f"{k} ({v})" for k, v in p["themes"][:3]) + ".")
    sug = [f"Re-teach {t} with a worked example and a short formative check next session." for t in weak]
    for q in p.get("hard_items", [])[:2]:
        sug.append(f"Review the question '{_cap(q['question'], 90)}' - only {q['p_value'] * 100:.0f}% answered correctly" + (f"; the most common wrong option was {q['top_distractor']}." if q.get("top_distractor") else "."))
    for m in p.get("missing", [])[:3]:
        sug.append(f"Many answers missed the idea '{m}': add it explicitly to notes or slides.")
    if "pace" in dict(p.get("themes", [])):
        sug.append("Several students found the pace too fast: add pause points or a mid-lecture check.")
    return {"summary": " ".join(bits) or "Not enough data yet.", "weak_topics": weak, "suggestions": sug or ["Collect more submissions or feedback to surface patterns."]}


# ---------------------------------------------------------------- chat
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_dates(msg: str, today: date) -> list[str]:
    out = [m for m in re.findall(r"\d{4}-\d{2}-\d{2}", msg)]
    for d, mo, y in re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([a-z]{3})[a-z]*\.?(?:,?\s+(\d{4}))?", msg.lower()):
        if mo in _MONTHS:
            yr = int(y) if y else today.year
            try:
                dt = date(yr, _MONTHS[mo], int(d))
                if not y and dt < today:
                    dt = date(yr + 1, _MONTHS[mo], int(d))
                out.append(dt.isoformat())
            except ValueError:
                pass
    return list(dict.fromkeys(out))


def _answer(msg: str, passages: list[dict]) -> dict:
    if not passages:
        return {"reply": "I could not find anything about that in your approved course material. Upload a relevant file (or approve a source) and ask again.",
                "clarification": "Which material should I use for this?", "action": "none", "args": {}, "grounding": []}
    q = set(stems(msg))
    ask = re.search(r"(?:what (?:is|are|does)|define|explain|describe|meaning of)\s+(?:an?\s+|the\s+)?(.+?)[?.!]*$", msg.strip(), re.I)
    asked = set(stems(ask.group(1))) if ask else set()
    scored = []
    for pas in passages:
        for s in sentences(pas["text"]):
            ts = set(stems(s))
            if ts:
                boost = 2.0 if asked and _DEF.match(s) and asked <= set(stems(subject(s))) | asked and asked & set(stems(subject(s))) else 0.0
                scored.append((len(q & ts) / (len(q) ** 0.5 * len(ts) ** 0.25 + 1e-9) + boost, s, pas["tag"]))
    scored.sort(key=lambda x: -x[0])
    seen, dedup = set(), []
    for x in scored:  # overlapping chunks repeat sentences
        k = " ".join(x[1].split())[:80]
        if k not in seen:
            seen.add(k); dedup.append(x)
    scored = dedup
    if scored and scored[0][0] >= 2.0:  # a definition of the asked term: answer with it (+ one neighbour from the same passage)
        top = scored[0]
        same = [x for x in scored[1:] if x[2] == top[2] and x[0] > 0.2][:1]
        pick = [top] + same
    else:
        pick = [x for x in scored[:3] if x[0] > 0] or scored[:2]
    reply = "From your material: " + " ".join(f"{_cap(_strip_label(s), 280)} [{t}]" for _, s, t in pick)
    return {"reply": reply, "action": "none", "args": {}, "grounding": _g(*[t for _, _, t in pick]), "clarification": ""}


def chat(p: dict) -> dict:
    msg, low = p["message"], p["message"].lower()
    today = date.fromisoformat(p["today"])
    focus = p.get("focus_lecture")  # {id, seq_no, topic, duration_min}
    lectures = p.get("lectures", [])
    num = re.search(r"lecture\s*#?(\d+)", low)
    target = None
    if num:
        target = next((l for l in lectures if l["seq_no"] == int(num.group(1))), None)
        if target is None:
            return {"reply": f"There is no lecture {num.group(1)} in this course yet.", "action": "none", "args": {}, "grounding": [], "clarification": ""}
    target = target or focus
    lid = target["id"] if target else None

    def need_lecture(what):
        return {"reply": f"Which lecture should I {what}? Open one in the Lectures tab or say 'lecture 3'.", "action": "none", "args": {}, "grounding": [], "clarification": "Which lecture?"}

    mins = re.search(r"(\d{2,3})\s*(?:-|\s)?\s*(?:min|minute)", low)
    if mins and re.search(r"make|change|set|shorten|extend|reduce|increase|cut", low) and not re.search(r"quiz|test|exam", low):
        if lid is None:
            return need_lecture("resize")
        return {"reply": f"Setting lecture {target['seq_no']} to {mins.group(1)} minutes and re-fitting its plan.", "action": "set_duration", "args": {"lecture_id": lid, "minutes": int(mins.group(1))}, "grounding": [], "clarification": ""}
    dates = parse_dates(msg, today)
    if re.search(r"holiday|cancel|no class|skip|off on|missed|miss(?:ed)?|absent|sick", low):
        if re.search(r"missed|miss\b|absent|sick|could not|couldn't|didn't|did not", low) and (num or focus):
            return {"reply": f"Previewing the schedule with lecture {target['seq_no']} marked missed.", "action": "recalibrate", "args": {"missed_lecture_ids": [lid], "blocked_dates": [], "apply": False}, "grounding": [], "clarification": ""}
        if dates:
            return {"reply": "Previewing the schedule with " + ", ".join(dates) + " blocked. Say 'apply' to commit.", "action": "recalibrate", "args": {"missed_lecture_ids": [], "blocked_dates": dates, "reason": "holiday", "apply": False}, "grounding": [], "clarification": ""}
        return {"reply": "Which date should I block?", "action": "none", "args": {}, "grounding": [], "clarification": "Which date?"}
    if re.fullmatch(r"\s*(yes,? )?(please )?apply( it| that| the schedule)?[.!]?\s*", low) or "apply the schedule" in low:
        return {"reply": "Applying the previewed schedule.", "action": "recalibrate", "args": p.get("pending_recalibration") or {"apply": True}, "grounding": [], "clarification": ""}
    if re.search(r"\b(quiz|mcq|test paper|question paper|assessment|exam questions|generate questions|make questions)\b", low):
        n = re.search(r"(\d+)\s*(?:mcq|question|multiple)", low)
        topics = [target["topic"]] if target else [l["topic"] for l in lectures if l["status"] != "cancelled"][:3]
        if not topics:
            return need_lecture("base the quiz on")
        return {"reply": "Drafting a quiz on " + ", ".join(topics) + " (draft until you approve it).", "action": "generate_assessment",
                "args": {"topics": topics, "mcq": int(n.group(1)) if n else 5, "short": 2, "long": 1}, "grounding": [], "clarification": ""}
    if re.search(r"\b(trail|teaser|pre-class|post-class|practice questions|summary for students)\b", low):
        return need_lecture("build the learning trail for") if lid is None else {"reply": f"Building the learning trail for lecture {target['seq_no']}.", "action": "generate_trail", "args": {"lecture_id": lid}, "grounding": [], "clarification": ""}
    if re.search(r"\b(teaching support|activities|activity|industry|misconception|alternative explanation|analogy|interactive)\b", low) and re.search(r"generate|suggest|give|need|create|show|ideas|what", low):
        return need_lecture("support") if lid is None else {"reply": f"Generating teaching support for lecture {target['seq_no']}.", "action": "generate_support", "args": {"lecture_id": lid}, "grounding": [], "clarification": ""}
    if re.search(r"\b(plan|lesson plan|outline|structure)\b", low) and re.search(r"generate|create|make|build|prepare|draft|regenerate|new", low):
        return need_lecture("plan") if lid is None else {"reply": f"Generating a plan for lecture {target['seq_no']}: {target['topic']}.", "action": "generate_plan", "args": {"lecture_id": lid}, "grounding": [], "clarification": ""}
    if re.search(r"\b(add|create|remind|schedule)\b", low) and re.search(r"\b(task|reminder|deadline|assignment|due|quiz on|exam)\b", low):
        d = dates[0] if dates else None
        title = re.sub(r"^(please\s+)?(add|create|remind me to|schedule)\s+(a\s+|an\s+)?(task\s*:?\s*)?", "", msg, flags=re.I).strip(" .")
        title = re.sub(r"\b(due|by|on)\s+\d.*$", "", title, flags=re.I).strip(" .") or title
        if not d:
            return {"reply": "When is it due?", "action": "none", "args": {}, "grounding": [], "clarification": "Due date?"}
        kind = "assignment" if "assignment" in low else "quiz" if "quiz" in low else "exam" if "exam" in low else "task"
        return {"reply": f"Adding {kind} '{title}' due {d}, with preparation reminders.", "action": "add_task", "args": {"title": title, "due_date": d, "kind": kind}, "grounding": [], "clarification": ""}
    if re.search(r"\b(analytics|weak|struggl|performance|common mistakes|how did (?:the )?(?:class|students)|feedback summary)\b", low):
        return {"reply": "Analysing submissions and feedback.", "action": "insights", "args": {}, "grounding": [], "clarification": ""}
    if re.search(r"\b(upcoming|pending|due soon|what.?s next|todo|to-do|reminders?)\b", low):
        return {"reply": "Here is what is coming up.", "action": "show_timeline", "args": {}, "grounding": [], "clarification": ""}
    return _answer(msg, p.get("passages", []))


def run(task: str, payload: dict) -> dict:
    return {"lecture_plan": plan, "teaching_support": support, "trail": trail, "assessment": assessment,
            "grade": grade, "insights": insights, "chat": chat}[task](payload)
