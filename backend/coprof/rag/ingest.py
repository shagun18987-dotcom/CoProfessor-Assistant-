"""Parse -> chunk -> embed -> index. Idempotent per source (re-running replaces its chunks)."""
from __future__ import annotations

import logging

import numpy as np
from sqlalchemy import delete
from sqlalchemy.orm import Session

from coprof.config import get_settings
from coprof.models import Chunk, Source
from coprof.rag import retriever
from coprof.rag.chunking import chunk_page
from coprof.rag.embeddings import embed_texts
from coprof.rag.parsers import ParseError, parse
from coprof.rag.vectorstore import get_store

log = logging.getLogger(__name__)


def ingest_source(db: Session, source_id: int) -> int:
    s = get_settings()
    src = db.get(Source, source_id)
    if src is None:
        raise ValueError("source vanished")
    src.status, src.error = "processing", ""
    db.commit()
    try:
        pages = parse(src.path)
        rows: list[tuple[int, int, str]] = []
        for page_no, text in pages:
            for ch in chunk_page(text, s.chunk_chars, s.chunk_overlap):
                rows.append((page_no, len(rows), ch))
        if not rows:
            raise ParseError("Document produced no usable passages.")
        vecs = np.concatenate([embed_texts([r[2] for r in rows[i:i + 64]]) for i in range(0, len(rows), 64)])
        get_store().delete_source(src.id)
        db.execute(delete(Chunk).where(Chunk.source_id == src.id))
        objs = [Chunk(source_id=src.id, course_id=src.course_id, page_no=p, ordinal=o, text=t,
                      embedding=v.astype(np.float32).tobytes() if s.vector_store == "local" else None) for (p, o, t), v in zip(rows, vecs)]
        db.add_all(objs)
        db.flush()
        get_store().upsert([c.id for c in objs], vecs, [{"course_id": src.course_id, "source_id": src.id} for c in objs])
        src.page_count, src.chunk_count, src.status = len(pages), len(objs), "indexed"
        db.commit()
        retriever.invalidate(src.course_id)
        log.info("indexed source=%s pages=%s chunks=%s", src.id, len(pages), len(objs))
        return len(objs)
    except Exception as exc:  # noqa: BLE001 - surface any failure to the professor
        db.rollback()
        src = db.get(Source, source_id)
        src.status, src.error = "failed", str(exc)[:500]
        db.commit()
        raise


def delete_source(db: Session, src: Source) -> None:
    get_store().delete_source(src.id)
    course_id = src.course_id
    db.execute(delete(Chunk).where(Chunk.source_id == src.id))
    db.delete(src)
    db.commit()
    retriever.invalidate(course_id)
