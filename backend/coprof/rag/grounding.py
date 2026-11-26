"""Grounded generation helpers.

The model is shown passages labelled [S1]..[Sk] and may cite only by tag. After generation a pure function
rejects any tag outside the window it was given and rewrites valid tags to chunk ids. Citation strings shown
to the professor are built from database metadata, never from model text.
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from coprof.models import Chunk, Source
from coprof.rag.retriever import Hit

_TAG = re.compile(r"\[?S(\d+)\]?")


def build_window(hits: list[Hit]) -> dict[str, Hit]:
    return {f"S{i}": h for i, h in enumerate(hits, 1)}


def render_context(window: dict[str, Hit], max_chars: int = 700) -> str:
    if not window:
        return "(no course material available)"
    return "\n\n".join(f"[{t}] (p.{h.page_no}, {h.source_title})\n{h.text[:max_chars]}" for t, h in window.items())


def payload_passages(window: dict[str, Hit]) -> list[dict]:
    return [{"tag": t, "text": h.text, "page": h.page_no, "source": h.source_title, "chunk_id": h.chunk_id} for t, h in window.items()]


def normalise_tags(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = [raw]
    out = []
    for r in raw:
        m = _TAG.search(str(r))
        if m:
            out.append(f"S{m.group(1)}")
    return list(dict.fromkeys(out))


def enforce(obj: Any, window: dict[str, Hit]) -> tuple[Any, int]:
    """Walk any structure; every dict with a `grounding` key is audited. Returns (obj, n_fabricated)."""
    bad = 0
    if isinstance(obj, dict):
        if "grounding" in obj:
            tags = normalise_tags(obj["grounding"])
            valid = [window[t].chunk_id for t in tags if t in window]
            bad += len(tags) - len(valid)
            obj["grounding"] = valid
            obj["grounded"] = bool(valid)
        for k, v in list(obj.items()):
            if k != "grounding":
                obj[k], b = enforce(v, window)
                bad += b
    elif isinstance(obj, list):
        res = [enforce(x, window) for x in obj]
        obj, bad = [r[0] for r in res], sum(r[1] for r in res)
    return obj, bad


def collect_chunk_ids(obj: Any) -> list[int]:
    ids: list[int] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "grounding":
                ids += [i for i in v if isinstance(i, int)]
            else:
                ids += collect_chunk_ids(v)
    elif isinstance(obj, list):
        for x in obj:
            ids += collect_chunk_ids(x)
    return list(dict.fromkeys(ids))


def citations_for(db: Session, chunk_ids: list[int]) -> dict[int, dict]:
    """Metadata-only citation records (source title, page, verbatim passage)."""
    if not chunk_ids:
        return {}
    rows = db.execute(select(Chunk, Source).join(Source, Source.id == Chunk.source_id).where(Chunk.id.in_(chunk_ids))).all()
    out = {}
    for c, s in rows:
        who = f"{s.authors}, " if s.authors else ""
        yr = f" ({s.year})" if s.year else ""
        out[c.id] = {"chunk_id": c.id, "label": f"{who}{s.title}{yr}, p. {c.page_no}", "page": c.page_no,
                     "source_id": s.id, "source": s.title, "text": c.text}
    return out
