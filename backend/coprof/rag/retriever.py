"""Hybrid retrieval: dense (vector store) + sparse (BM25) -> Reciprocal Rank Fusion -> rerank -> MMR.

All stages are restricted to the course's *approved, indexed* sources.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from coprof.config import get_settings
from coprof.models import Chunk, Source
from coprof.rag.bm25 import BM25
from coprof.rag.embeddings import embed_texts
from coprof.rag.text import stems
from coprof.rag.vectorstore import get_store

_bm25: dict[int, tuple[tuple, BM25]] = {}
_lock = threading.Lock()


@dataclass
class Hit:
    chunk_id: int
    text: str
    page_no: int
    source_id: int
    source_title: str
    score: float


def approved_source_ids(db: Session, course_id: int) -> list[int]:
    return list(db.scalars(select(Source.id).where(
        Source.course_id == course_id, Source.kind == "upload",
        Source.approval == "approved", Source.status == "indexed")))


def _bm25_for(db: Session, course_id: int) -> BM25:
    sig = tuple(db.execute(select(func.count(Chunk.id), func.coalesce(func.max(Chunk.id), 0))
                           .where(Chunk.course_id == course_id)).one())
    with _lock:
        hit = _bm25.get(course_id)
        if hit and hit[0] == sig:
            return hit[1]
    rows = db.execute(select(Chunk.id, Chunk.text).where(Chunk.course_id == course_id)).all()
    idx = BM25([r[0] for r in rows], [r[1] for r in rows])
    with _lock:
        _bm25[course_id] = (sig, idx)
    return idx


def _rrf(rankings: list[list[int]], k: int = 60) -> dict[int, float]:
    out: dict[int, float] = {}
    for r in rankings:
        for pos, cid in enumerate(r):
            out[cid] = out.get(cid, 0.0) + 1.0 / (k + pos + 1)
    return out


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def search(db: Session, course_id: int, query: str, k: int | None = None, source_ids: list[int] | None = None) -> list[Hit]:
    s = get_settings()
    k = k or s.retrieval_k
    allowed = source_ids if source_ids is not None else approved_source_ids(db, course_id)
    if not allowed or not query.strip():
        return []
    pool = max(k * 4, 30)

    qv = embed_texts([query], query=True)[0]
    dense = get_store().search(qv, course_id, allowed, pool)
    allowed_chunks = set(db.scalars(select(Chunk.id).where(Chunk.course_id == course_id, Chunk.source_id.in_(allowed))))
    sparse = _bm25_for(db, course_id).search(query, allowed_chunks, pool)

    fused = _rrf([[c for c, _ in dense], [c for c, _ in sparse]])
    if not fused:
        return []
    cand_ids = sorted(fused, key=lambda c: -fused[c])[:pool]
    rows = {c.id: c for c in db.scalars(select(Chunk).where(Chunk.id.in_(cand_ids)))}
    titles = dict(db.execute(select(Source.id, Source.title).where(Source.id.in_(allowed))).all())

    qs = set(stems(query))
    scores = dict(fused)
    if s.reranker == "cross-encoder":
        scores = _cross_encode(query, rows, cand_ids)
    elif s.reranker == "lexical":
        for cid in cand_ids:  # fused score + query-term coverage + phrase bonus
            ts = set(stems(rows[cid].text))
            cov = len(qs & ts) / len(qs) if qs else 0.0
            phrase = 0.5 if query.lower().strip("?. ") in rows[cid].text.lower() else 0.0
            scores[cid] = fused[cid] * 30 + cov + phrase

    ranked = sorted(cand_ids, key=lambda c: -scores[c])
    # MMR: avoid k near-duplicate passages
    chosen: list[int] = []
    sets = {c: set(stems(rows[c].text)) for c in ranked[: k * 3]}
    for c in ranked[: k * 3]:
        if len(chosen) >= k:
            break
        if all(_jaccard(sets[c], sets[o]) < 0.8 for o in chosen):
            chosen.append(c)
    return [Hit(c, rows[c].text, rows[c].page_no, rows[c].source_id, titles.get(rows[c].source_id, ""), scores[c])
            for c in chosen]


def _cross_encode(query, rows, ids):
    from sentence_transformers import CrossEncoder

    global _ce
    try:
        _ce
    except NameError:
        _ce = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
    sc = _ce.predict([(query, rows[i].text) for i in ids])
    return {i: float(x) for i, x in zip(ids, sc)}


def invalidate(course_id: int) -> None:
    with _lock:
        _bm25.pop(course_id, None)
