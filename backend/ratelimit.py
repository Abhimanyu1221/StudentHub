"""Small process-local sliding-window limiter.

This is deliberately dependency-free and covers a single container. When the
application is scaled horizontally, put a shared limiter at the edge or replace
this module with Redis-backed counters.
"""
from __future__ import annotations

import time
from collections import OrderedDict, deque
from threading import Lock

from fastapi import HTTPException

_buckets: OrderedDict[str, deque] = OrderedDict()
_lock = Lock()


def check(key: str, limit: int, window_seconds: int = 3600) -> None:
    now = time.monotonic()
    cutoff = now - window_seconds
    with _lock:
        bucket = _buckets.get(key)
        if bucket is None:
            bucket = deque()
            _buckets[key] = bucket
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        # Bound memory under abusive keys.
        if len(_buckets) > 20000:
            while len(_buckets) > 15000:
                _buckets.popitem(last=False)
        if len(bucket) >= limit:
            raise HTTPException(429, "Too many requests; try again later", headers={"Retry-After": str(window_seconds)})
        bucket.append(now)


def reset() -> None:
    with _lock:
        _buckets.clear()
