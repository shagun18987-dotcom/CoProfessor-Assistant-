"""Vector stores behind one interface.

LocalStore  - NumPy brute-force over embeddings persisted in the chunks table. Exact, zero-ops, fine up to ~1e5
              chunks per process. Used by the demo.
QdrantStore - HNSW with payload filtering (course_id / source_id). Used by the production profile; scales
              horizontally and is shared by every API replica.
Both enforce the *approved-sources* filter in the query itself, so an unapproved source can never be retrieved.
"""
from __future__ import annotations

import threading
from typing import Protocol

import numpy as np
from sqlalchemy import select

from coprof.config import get_settings


class VectorStore(Protocol):
    def upsert(self, ids: list[int], vecs: np.ndarray, payloads: list[dict]) -> None: ...
    def search(self, vec: np.ndarray, course_id: int, source_ids: list[int], k: int) -> list[tuple[int, float]]: ...
    def delete_source(self, source_id: int) -> None: ...


class LocalStore:
    """Embeddings live in SQL (source of truth). A per-course matrix cache is rebuilt when the chunk set changes."""

    def __init__(self):
        self._cache: dict[int, tuple[tuple, np.ndarray, np.ndarray, np.ndarray]] = {}
        self._lock = threading.Lock()

    def upsert(self, ids, vecs, payloads):  # persistence done by ingest (embedding column); just invalidate
        self._cache.clear()

    def delete_source(self, source_id):
        self._cache.clear()

    def _load(self, course_id: int):
        from sqlalchemy import func

        from coprof.db import SessionLocal
        from coprof.models import Chunk

        with SessionLocal() as db:
            sig = db.execute(select(func.count(Chunk.id), func.coalesce(func.max(Chunk.id), 0))
                             .where(Chunk.course_id == course_id)).one()
            sig = tuple(sig)
            hit = self._cache.get(course_id)
            if hit and hit[0] == sig:
                return hit
            rows = db.execute(select(Chunk.id, Chunk.source_id, Chunk.embedding)
                              .where(Chunk.course_id == course_id, Chunk.embedding.is_not(None))).all()
        dim = get_settings().embed_dim
        ids = np.array([r[0] for r in rows], dtype=np.int64)
        srcs = np.array([r[1] for r in rows], dtype=np.int64)
        mat = np.stack([np.frombuffer(r[2], dtype=np.float32) for r in rows]) if rows else np.zeros((0, dim), np.float32)
        with self._lock:
            self._cache[course_id] = (sig, ids, srcs, mat)
        return self._cache[course_id]

    def search(self, vec, course_id, source_ids, k):
        if not source_ids:
            return []
        _, ids, srcs, mat = self._load(course_id)
        if not len(ids):
            return []
        mask = np.isin(srcs, list(source_ids))
        if not mask.any():
            return []
        sims = mat[mask] @ vec.astype(np.float32)
        sel = ids[mask]
        top = np.argsort(-sims)[:k]
        return [(int(sel[i]), float(sims[i])) for i in top]


class QdrantStore:
    COLLECTION = "course_chunks"

    def __init__(self):
        from qdrant_client import QdrantClient, models

        s = get_settings()
        self.m = models
        self.client = QdrantClient(url=s.qdrant_url)
        names = [c.name for c in self.client.get_collections().collections]
        if self.COLLECTION not in names:
            self.client.create_collection(self.COLLECTION, vectors_config=models.VectorParams(
                size=s.embed_dim, distance=models.Distance.COSINE))
            for f in ("course_id", "source_id"):
                self.client.create_payload_index(self.COLLECTION, f, models.PayloadSchemaType.INTEGER)

    def upsert(self, ids, vecs, payloads):
        pts = [self.m.PointStruct(id=i, vector=v.tolist(), payload=p) for i, v, p in zip(ids, vecs, payloads)]
        for i in range(0, len(pts), 256):
            self.client.upsert(self.COLLECTION, points=pts[i:i + 256], wait=True)

    def search(self, vec, course_id, source_ids, k):
        if not source_ids:
            return []
        m = self.m
        flt = m.Filter(must=[m.FieldCondition(key="course_id", match=m.MatchValue(value=course_id)),
                             m.FieldCondition(key="source_id", match=m.MatchAny(any=list(source_ids)))])
        res = self.client.query_points(self.COLLECTION, query=vec.tolist(), query_filter=flt, limit=k).points
        return [(int(r.id), float(r.score)) for r in res]

    def delete_source(self, source_id):
        m = self.m
        self.client.delete(self.COLLECTION, points_selector=m.FilterSelector(filter=m.Filter(
            must=[m.FieldCondition(key="source_id", match=m.MatchValue(value=source_id))])))


_store: VectorStore | None = None


def get_store() -> VectorStore:
    global _store
    if _store is None:
        _store = QdrantStore() if get_settings().vector_store == "qdrant" else LocalStore()
    return _store


def reset_store() -> None:
    global _store
    _store = None
