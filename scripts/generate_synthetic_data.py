"""Generate synthetic course material + evaluation sets.

  python scripts/generate_synthetic_data.py [--out data/synthetic]

Produces per course: textbook.pdf (+ notes.docx and slides.pptx for the OS course to exercise every parser),
and an eval_qa.json (question -> gold sentence) used by scripts/eval_rag.py. Deterministic: same output each run.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from knowledge_base import COURSES, FEEDBACK_POOL  # noqa: E402


def _ascii(s: str) -> str:
    return s.encode("latin-1", "replace").decode("latin-1")


def paragraphs(t: dict) -> list[str]:
    d = [x[1] for x in t["defs"]]
    return [" ".join(d[:2] + [t["example"]]), " ".join(d[2:] + [t["industry"]]), " ".join([t["analogy"], t["misconception"]])]


def build_pdf(course: dict, path: Path) -> None:
    from fpdf import FPDF

    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(True, 18)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 26)
    pdf.ln(50)
    pdf.multi_cell(0, 12, _ascii(course["book"]["title"]), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 14)
    pdf.ln(6)
    pdf.multi_cell(0, 8, _ascii(f"{course['book']['authors']}  |  {course['book']['year']}"), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(10)
    pdf.set_font("Helvetica", "I", 11)
    pdf.multi_cell(0, 6, _ascii("Synthetic teaching text generated for the CoProfessor demo. " + course["objectives"]), align="C", new_x="LMARGIN", new_y="NEXT")
    for n, t in enumerate(course["topics"], 1):
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 18)
        pdf.multi_cell(0, 10, _ascii(f"Chapter {n}: {t['title']}"), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
        pdf.set_font("Helvetica", "", 11.5)
        for p in paragraphs(t):
            pdf.multi_cell(0, 6.2, _ascii(p), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(3)
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(path))


def build_docx(course: dict, path: Path) -> None:
    import docx

    d = docx.Document()
    d.add_heading(f"{course['title']} - Lecture Notes", 0)
    for t in course["topics"]:
        d.add_heading(t["title"], 1)
        for term, sent in t["defs"]:
            d.add_paragraph(sent, style="List Bullet")
        d.add_paragraph(t["example"])
    d.save(str(path))


def build_pptx(course: dict, path: Path) -> None:
    from pptx import Presentation

    prs = Presentation()
    for t in course["topics"]:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = t["title"]
        s.placeholders[1].text = "\n".join(x[1] for x in t["defs"][:3])
        s.notes_slide.notes_text_frame.text = t["industry"]
    prs.save(str(path))


def build_eval(courses: list[dict]) -> dict:
    qa = {}
    for c in courses:
        rows = []
        for t in c["topics"]:
            for term, sent in t["defs"]:
                body = sent.split(" is ", 1)[-1] if " is " in sent else sent
                frag = " ".join(body.rstrip(".").split()[:9])
                rows.append({"question": f"What is {term.lower()}?", "gold": sent, "topic": t["title"], "kind": "term"})
                rows.append({"question": f"Which concept is described as {frag}?", "gold": sent, "topic": t["title"], "kind": "paraphrase"})
            rows.append({"question": f"Give an example related to {t['title'].lower()}.", "gold": t["example"], "topic": t["title"], "kind": "example"})
            rows.append({"question": f"What is a common misconception about {t['title'].lower()}?", "gold": t["misconception"], "topic": t["title"], "kind": "misconception"})
        qa[c["key"]] = rows
    return qa


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    meta = []
    for c in COURSES:
        d = out / c["key"]
        d.mkdir(exist_ok=True)
        build_pdf(c, d / "textbook.pdf")
        files = ["textbook.pdf"]
        if c["key"] == "os":
            build_docx(c, d / "notes.docx")
            build_pptx(c, d / "slides.pptx")
            files += ["notes.docx", "slides.pptx"]
        meta.append({"key": c["key"], "title": c["title"], "code": c["code"], "files": files, "topics": [t["title"] for t in c["topics"]]})
    (out / "eval_qa.json").write_text(json.dumps(build_eval(COURSES), indent=1), encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"synthetic data written to {out} ({sum(len(m['files']) for m in meta)} files)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "data" / "synthetic"))
    main(Path(ap.parse_args().out))
