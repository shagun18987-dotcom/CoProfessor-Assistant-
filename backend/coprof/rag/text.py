"""Shared text utilities: cleaning, tokenising, sentence splitting."""
from __future__ import annotations

import re

STOP = set("""a an the and or but if of to in on at by for with from as is are was were be been being this that these those it its
into than then so such can could should would may might will shall do does did not no nor we you they he she i our your their
which who whom what when where why how also more most other some any each both about over under between within without per via""".split())

_LIG = {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl",
        "‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "•": "-", " ": " "}
_TOKEN = re.compile(r"[a-z0-9][a-z0-9\-\+#\.]*[a-z0-9]|[a-z0-9]")


def clean(text: str) -> str:
    for k, v in _LIG.items():
        text = text.replace(k, v)
    text = re.sub(r"[\x00-\x08\x0b-\x1f�]", " ", text)
    text = re.sub(r"-\n(?=[a-z])", "", text)  # de-hyphenate line wraps
    text = re.sub(r"(?<!\n)[ \t]*\n(?!\n|[ \t]*\n|[-*]\s)[ \t]*", " ", text)  # unwrap hard line breaks inside paragraphs
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def tokens(text: str, stop: bool = True) -> list[str]:
    out = [t.strip(".-") for t in _TOKEN.findall(text.lower())]
    out = [t for t in out if t]
    return [t for t in out if t not in STOP] if stop else out


def stem(w: str) -> str:
    for suf in ("ations", "ation", "ings", "ing", "edly", "ed", "ies", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)] + ("y" if suf == "ies" else "")
    return w


def stems(text: str) -> list[str]:
    return [stem(t) for t in tokens(text)]


_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'\(\[])|\n{2,}")


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT.split(text) if s and len(s.strip()) > 2]
