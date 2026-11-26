"""Sentence-aware chunking. A chunk never crosses a page boundary, so page_no is exact."""
from __future__ import annotations

from coprof.rag.text import sentences


def chunk_page(text: str, size: int = 900, overlap: int = 120) -> list[str]:
    sents = sentences(text) or [text]
    chunks, cur = [], ""
    for s in sents:
        if len(s) > size:  # hard-wrap pathological sentences
            for i in range(0, len(s), size - overlap):
                if cur:
                    chunks.append(cur); cur = ""
                chunks.append(s[i:i + size])
            continue
        if cur and len(cur) + len(s) + 1 > size:
            chunks.append(cur)
            tail = cur[-overlap:]
            cur = (tail[tail.find(" ") + 1:] + " " if overlap and " " in tail else "") + s
        else:
            cur = (cur + " " + s).strip()
    if cur.strip():
        chunks.append(cur.strip())
    return [c for c in chunks if len(c) > 25]
