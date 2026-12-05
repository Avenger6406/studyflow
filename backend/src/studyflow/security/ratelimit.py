"""A small in-process sliding-window rate limiter.

Good enough for one instance. With several replicas this moves to Redis; the
interface stays the same (see docs/architecture.md, "Scaling out").
"""

from __future__ import annotations

import threading
import time
from collections import deque


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window_seconds: float) -> float | None:
        """Record a hit. Returns ``None`` if allowed, else seconds until the next hit is allowed."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= window_seconds:
                hits.popleft()
            if len(hits) >= limit:
                return max(0.0, window_seconds - (now - hits[0]))
            hits.append(now)
            if len(self._hits) > 50_000:  # crude memory bound against key flooding
                self._evict(now, window_seconds)
            return None

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def _evict(self, now: float, window_seconds: float) -> None:
        for key in [k for k, v in self._hits.items() if not v or now - v[-1] >= window_seconds]:
            del self._hits[key]
