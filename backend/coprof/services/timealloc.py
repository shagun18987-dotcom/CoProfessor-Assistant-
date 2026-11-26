"""Exact integer minute allocation (largest-remainder). The model gives weights; code does the arithmetic."""
from __future__ import annotations


def apportion(weights: list[float], total: int, floor: int = 2) -> list[int]:
    n = len(weights)
    if n == 0:
        return []
    if total < n * floor:
        raise ValueError(f"{total} minutes cannot fit {n} segments at a {floor}-minute minimum")
    w = [max(float(x), 0.01) for x in weights]
    spare = total - n * floor
    s = sum(w)
    raw = [spare * x / s for x in w]
    base = [int(r) for r in raw]
    left = spare - sum(base)
    for i in sorted(range(n), key=lambda i: -(raw[i] - base[i]))[:left]:
        base[i] += 1
    return [floor + b for b in base]


def fit_weights(weights: list[float], total: int, floor: int = 2) -> tuple[list[int], list[int]]:
    """Like apportion, but drops the lowest-weight segments until the rest fit. Returns (minutes, kept_indices)."""
    keep = list(range(len(weights)))
    while len(keep) * floor > total and len(keep) > 1:
        keep.remove(min(keep, key=lambda i: weights[i]))
    return apportion([weights[i] for i in keep], total, floor), keep
