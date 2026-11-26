"""Small, dependency-free BM25 (Okapi) used for the sparse half of hybrid retrieval."""
from __future__ import annotations

import math
from collections import Counter

from coprof.rag.text import stems


class BM25:
    def __init__(self, ids: list[int], docs: list[str], k1: float = 1.4, b: float = 0.75):
        self.ids, self.k1, self.b = ids, k1, b
        self.tf = [Counter(stems(d)) for d in docs]
        self.len = [sum(t.values()) for t in self.tf]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 1.0
        df: Counter = Counter()
        for t in self.tf:
            df.update(t.keys())
        n = len(docs)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}

    def search(self, query: str, allowed: set[int] | None, k: int) -> list[tuple[int, float]]:
        q = stems(query)
        scores = []
        for i, tf in enumerate(self.tf):
            cid = self.ids[i]
            if allowed is not None and cid not in allowed:
                continue
            s = 0.0
            for w in q:
                f = tf.get(w)
                if f:
                    s += self.idf[w] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
            if s > 0:
                scores.append((cid, s))
        scores.sort(key=lambda x: -x[1])
        return scores[:k]
