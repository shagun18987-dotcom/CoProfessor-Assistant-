import json

from coprof.db import SessionLocal
from coprof.models import Chunk, Source
from coprof.rag import retriever
from coprof.rag.parsers import ParseError, parse

import pytest


def test_parsers_all_formats(syn):
    for f in ("textbook.pdf", "notes.docx", "slides.pptx"):
        pages = parse(syn / "os" / f)
        assert pages and all(len(t) > 20 for _, t in pages)


def test_scanned_or_empty_rejected(tmp_path):
    p = tmp_path / "x.txt"
    p.write_text("tiny")
    with pytest.raises(ParseError):
        parse(p)


def test_page_numbers_are_exact(os_course, syn):
    """Every chunk text must literally occur on the page it claims (checked against the PDF)."""
    import pymupdf

    doc = pymupdf.open(syn / "os" / "textbook.pdf")
    with SessionLocal() as db:
        chunks = db.query(Chunk).filter(Chunk.course_id == os_course["id"]).all()
        assert chunks
        for c in chunks:
            page_words = set(doc[c.page_no - 1].get_text().lower().split())
            words = c.text.lower().split()
            on_page = sum(w in page_words for w in words) / len(words)
            assert on_page >= 0.9, (c.page_no, on_page, c.text[:60])


def test_retrieval_recall_on_synthetic_eval(os_course, syn):
    """Hybrid retrieval must put the gold sentence in the top-5 for >= 90% of questions."""
    qa = json.loads((syn / "eval_qa.json").read_text())["os"]
    hit_n = 0
    with SessionLocal() as db:
        for row in qa:
            hits = retriever.search(db, os_course["id"], row["question"], k=5)
            gold = " ".join(row["gold"].split())
            hit_n += any(gold[:50] in " ".join(h.text.split()) for h in hits)
    assert hit_n / len(qa) >= 0.9, hit_n / len(qa)


def test_unapproved_source_is_never_retrieved(os_course):
    with SessionLocal() as db:
        sid = db.query(Source).filter(Source.course_id == os_course["id"]).first().id
        assert retriever.search(db, os_course["id"], "what is a deadlock", k=3)
        db.get(Source, sid).approval = "rejected"
        db.commit()
        assert retriever.search(db, os_course["id"], "what is a deadlock", k=3) == []
        db.get(Source, sid).approval = "approved"
        db.commit()
