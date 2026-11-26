"""RAG evaluation on the synthetic corpus: recall@k and MRR for dense-only, BM25-only and the hybrid pipeline.

  python scripts/eval_rag.py [--k 5] [--json out.json]

Runs in a throw-away data directory. Gold = the chunk containing the sentence the question was written from.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="coprof-eval-")
os.environ.update({"LLM_PROVIDER": "offline", "EMBEDDED_WORKER": "false"})
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).parent))


def main(k: int, out: str | None) -> None:
    import generate_synthetic_data as gen
    from knowledge_base import COURSES

    from coprof.config import get_settings
    from coprof.db import SessionLocal, init_db
    from coprof.models import Chunk, Course, Source, User
    from coprof.rag import retriever
    from coprof.rag.embeddings import embed_texts
    from coprof.rag.ingest import ingest_source
    from coprof.rag.vectorstore import get_store

    s = get_settings()
    syn = s.data_dir / "synthetic"
    gen.main(syn)
    qa = json.loads((syn / "eval_qa.json").read_text())
    init_db()
    results: dict[str, dict] = {}
    with SessionLocal() as db:
        u = User(email="e@e.e", password_hash="x")
        db.add(u); db.commit()
        for c in COURSES:
            course = Course(owner_id=u.id, title=c["title"])
            db.add(course); db.commit()
            src = Source(course_id=course.id, title=c["book"]["title"], filename="textbook.pdf", path=str(syn / c["key"] / "textbook.pdf"), sha256=c["key"], status="pending")
            db.add(src); db.commit()
            ingest_source(db, src.id)
            chunks = db.query(Chunk).filter(Chunk.course_id == course.id).all()
            norm = {ch.id: " ".join(ch.text.split()) for ch in chunks}
            allowed = retriever.approved_source_ids(db, course.id)

            def gold_ids(gold: str) -> set[int]:
                g = " ".join(gold.split())[:60]
                return {i for i, t in norm.items() if g in t}

            def dense(q):
                return [i for i, _ in get_store().search(embed_texts([q], query=True)[0], course.id, allowed, k)]

            def sparse(q):
                allowed_chunks = set(norm)
                return [i for i, _ in retriever._bm25_for(db, course.id).search(q, allowed_chunks, k)]

            def hybrid(q):
                return [h.chunk_id for h in retriever.search(db, course.id, q, k=k)]

            for name, fn in (("dense (hashing)", dense), ("bm25", sparse), ("hybrid + rerank + MMR", hybrid)):
                r = results.setdefault(name, {"hit": [], "rr": [], "lat": [], "by_kind": {}})
                for row in qa[c["key"]]:
                    gold = gold_ids(row["gold"])
                    t0 = time.time()
                    ranked = fn(row["question"])
                    r["lat"].append((time.time() - t0) * 1000)
                    pos = next((i for i, cid in enumerate(ranked) if cid in gold), None)
                    r["hit"].append(pos is not None)
                    r["rr"].append(1 / (pos + 1) if pos is not None else 0.0)
                    r["by_kind"].setdefault(row["kind"], []).append(pos is not None)
    n = len(results["bm25"]["hit"])
    print(f"\nRAG evaluation - {n} questions over {len(COURSES)} courses, k={k}\n")
    print(f"{'pipeline':26} {'recall@'+str(k):>9} {'MRR':>7} {'p50 ms':>8} {'p95 ms':>8}   by question kind")
    summary = {}
    for name, r in results.items():
        lat = sorted(r["lat"])
        kinds = "  ".join(f"{kd}={sum(v)/len(v):.2f}" for kd, v in sorted(r["by_kind"].items()))
        row = {"recall": sum(r["hit"]) / n, "mrr": statistics.mean(r["rr"]), "p50_ms": lat[len(lat) // 2], "p95_ms": lat[int(len(lat) * .95)]}
        summary[name] = row
        print(f"{name:26} {row['recall']:9.3f} {row['mrr']:7.3f} {row['p50_ms']:8.1f} {row['p95_ms']:8.1f}   {kinds}")
    if out:
        Path(out).write_text(json.dumps(summary, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--json")
    a = ap.parse_args()
    main(a.k, a.json)
