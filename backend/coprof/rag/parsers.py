"""Document parsers -> list of (page_number, text). Page numbers are exact, never estimated."""
from __future__ import annotations

from pathlib import Path

from coprof.rag.text import clean

SUPPORTED = {".pdf", ".docx", ".pptx", ".txt", ".md"}


class ParseError(ValueError):
    pass


def _term(t: str) -> str:
    t = t.strip()
    return t if not t or t[-1] in ".!?:;" else t + "."


def parse(path: str | Path) -> list[tuple[int, str]]:
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in SUPPORTED:
        raise ParseError(f"Unsupported file type '{ext}'. Supported: {', '.join(sorted(SUPPORTED))}")
    pages = {".pdf": _pdf, ".docx": _docx, ".pptx": _pptx}.get(ext, _plain)(p)
    pages = [(n, clean(t)) for n, t in pages]
    pages = [(n, t) for n, t in pages if len(t) > 20]
    if not pages:
        raise ParseError("No extractable text found (scanned/image-only file?). OCR is not enabled.")
    return pages


def _pdf(p: Path):
    import pymupdf

    with pymupdf.open(p) as doc:
        if doc.needs_pass:
            raise ParseError("PDF is password protected.")
        out = []
        for i, page in enumerate(doc):  # block-aware: headings stay separate from the paragraph below them
            blocks = [b[4].strip() for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
            out.append((i + 1, "\n\n".join(_term(b) if len(b) < 90 and "\n" not in b.strip() else b for b in blocks)))
        return out


def _docx(p: Path):
    import docx

    d = docx.Document(str(p))
    paras = [_term(x.text) for x in d.paragraphs if x.text.strip()]
    # Word has no fixed pages: group ~3500 chars as a pseudo-page so citations stay stable.
    pages, buf, n = [], "", 1
    for para in paras:
        buf += para + "\n\n"
        if len(buf) > 3500:
            pages.append((n, buf)); n += 1; buf = ""
    if buf:
        pages.append((n, buf))
    return pages


def _pptx(p: Path):
    from pptx import Presentation

    out = []
    for i, slide in enumerate(Presentation(str(p)).slides, 1):
        parts = []
        for shp in slide.shapes:
            if shp.has_text_frame:
                parts.append("\n".join(_term(l) for l in shp.text_frame.text.split("\n") if l.strip()))
        if slide.has_notes_slide:
            parts.append(_term(slide.notes_slide.notes_text_frame.text))
        out.append((i, "\n".join(parts)))
    return out


def _plain(p: Path):
    text = p.read_text(encoding="utf-8", errors="ignore")
    step = 3500
    return [(i // step + 1, text[i:i + step]) for i in range(0, len(text), step)] or []
