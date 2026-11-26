"""Sliding-window rate limiter. In-memory by default; Redis-backed when REDIS_URL is set (shared across replicas)."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from coprof.config import get_settings

_mem: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()
_redis = None


def _r():
    global _redis
    if _redis is None and get_settings().redis_url:
        import redis

        _redis = redis.Redis.from_url(get_settings().redis_url)
    return _redis


def hit(key: str, limit: int, window: int = 60) -> bool:
    r = _r()
    if r is not None:
        try:
            k = f"rl:{key}:{int(time.time() // window)}"
            n = r.incr(k)
            if n == 1:
                r.expire(k, window * 2)
            return n <= limit
        except Exception:  # noqa: BLE001 - fail open if redis is down
            return True
    now = time.time()
    with _lock:
        q = _mem[key]
        while q and q[0] < now - window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


def general_limit(request: Request) -> None:
    ip = request.client.host if request.client else "?"
    if not hit(f"gen:{ip}", get_settings().rate_limit_per_min):
        raise HTTPException(429, "Too many requests - slow down.")


def llm_limit(request: Request) -> None:
    ip = request.client.host if request.client else "?"
    if not hit(f"llm:{ip}", get_settings().llm_rate_limit_per_min):
        raise HTTPException(429, "Generation rate limit reached - wait a minute.")
