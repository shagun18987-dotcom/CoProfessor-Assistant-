"""Embedding providers behind one function.

hashing              deterministic feature-hashing (unigrams+bigrams, signed, sublinear tf). No download,
                     no key, runs anywhere. Retrieval relies on hybrid BM25 fusion to cover semantics.
sentence-transformers  local dense model (pip install sentence-transformers).
openai / gemini      hosted dense embeddings.
"""
from __future__ import annotations

import hashlib
import logging
import math
from functools import lru_cache

import httpx
import numpy as np

from coprof.config import get_settings
from coprof.rag.text import stem, tokens

log = logging.getLogger(__name__)


def _h(tok: str) -> int:
    return int.from_bytes(hashlib.blake2b(tok.encode(), digest_size=8).digest(), "little")


def hashing_embed(text: str, dim: int) -> np.ndarray:
    toks = [stem(t) for t in tokens(text)]
    feats = toks + [a + "_" + b for a, b in zip(toks, toks[1:])]
    v = np.zeros(dim, dtype=np.float32)
    counts: dict[str, int] = {}
    for f in feats:
        counts[f] = counts.get(f, 0) + 1
    for f, c in counts.items():
        h = _h(f)
        w = (1 + math.log(c)) * (1.0 if "_" not in f else 0.6)
        v[h % dim] += w * (1 if (h >> 32) & 1 else -1)
    n = np.linalg.norm(v)
    return v / n if n else v


@lru_cache(maxsize=1)
def _st_model(name: str):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(name or "sentence-transformers/all-MiniLM-L6-v2")


def embed_texts(texts: list[str], query: bool = False) -> np.ndarray:
    s = get_settings()
    if not texts:
        return np.zeros((0, s.embed_dim), dtype=np.float32)
    p = s.embed_provider
    if p == "hashing":
        return np.stack([hashing_embed(t, s.embed_dim) for t in texts])
    if p == "sentence-transformers":
        return np.asarray(_st_model(s.embed_model).encode(texts, normalize_embeddings=True), dtype=np.float32)
    if p == "openai":
        base = (s.llm_base_url or "https://api.openai.com/v1").rstrip("/")
        out = []
        with httpx.Client(timeout=60) as c:
            for i in range(0, len(texts), 64):
                r = c.post(f"{base}/embeddings", headers={"Authorization": f"Bearer {s.llm_api_key}"},
                           json={"model": s.embed_model or "text-embedding-3-small", "input": texts[i:i + 64]})
                r.raise_for_status()
                out += [d["embedding"] for d in r.json()["data"]]
        return np.asarray(out, dtype=np.float32)
    if p == "gemini":
        model = s.embed_model or "gemini-embedding-001"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents"
        out = []
        with httpx.Client(timeout=60) as c:
            for i in range(0, len(texts), 50):
                reqs = [{"model": f"models/{model}", "content": {"parts": [{"text": t}]},
                         "taskType": "RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT",
                         "outputDimensionality": s.embed_dim} for t in texts[i:i + 50]]
                r = c.post(url, headers={"x-goog-api-key": s.llm_api_key}, json={"requests": reqs})
                r.raise_for_status()
                out += [e["values"] for e in r.json()["embeddings"]]
        a = np.asarray(out, dtype=np.float32)
        return a / np.clip(np.linalg.norm(a, axis=1, keepdims=True), 1e-9, None)
    raise ValueError(f"unknown embed_provider {p}")


def embed_dim() -> int:
    s = get_settings()
    return s.embed_dim
