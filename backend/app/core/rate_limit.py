"""Bounded-memory in-process sliding-window API rate limiter.

Suitable for a single-process standalone CloudDeploy installation. Multi-worker
deployments would need shared state (e.g., Redis) for global rate limiting.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque


class ApiRateLimiter:
    """Thread-safe sliding-window rate limiter with TTL eviction and cap."""

    def __init__(self, *, max_entries: int = 10_000) -> None:
        self._max_entries = max(1, max_entries)
        self._buckets: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()

    def _evict_expired(self, now: float, window_seconds: float, *, enforce_cap: bool) -> None:
        cutoff = now - window_seconds
        expired_keys = [
            key
            for key, timestamps in self._buckets.items()
            if not timestamps or timestamps[-1] <= cutoff
        ]
        for key in expired_keys:
            self._buckets.pop(key, None)

        if enforce_cap and len(self._buckets) >= self._max_entries:
            # Prefer evicting entries with the oldest recent hit.
            removable = sorted(
                self._buckets.items(),
                key=lambda item: item[1][-1] if item[1] else 0.0,
            )
            overflow = len(self._buckets) - self._max_entries + 1
            for key, _ in removable[:overflow]:
                self._buckets.pop(key, None)

    def check_and_record(
        self,
        bucket: str,
        client_key: str,
        limit: int,
        window_seconds: int = 60,
    ) -> tuple[bool, int]:
        """Return ``(allowed, retry_after_seconds)`` for this request."""
        now = time.monotonic()
        cutoff = now - window_seconds
        key = (bucket, client_key)

        with self._lock:
            existing = self._buckets.get(key)
            self._evict_expired(now, window_seconds, enforce_cap=existing is None)
            timestamps = self._buckets.get(key)
            if timestamps is None:
                timestamps = deque()
                self._buckets[key] = timestamps

            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            if len(timestamps) >= limit:
                retry_after = max(1, int(math.ceil(timestamps[0] + window_seconds - now)))
                return False, retry_after

            timestamps.append(now)
            return True, 0

    def reset(self) -> None:
        """Clear all recorded rate-limit buckets (used in tests)."""
        with self._lock:
            self._buckets.clear()


_rate_limiter = ApiRateLimiter()


def get_api_rate_limiter() -> ApiRateLimiter:
    """Return the process-wide API rate limiter."""
    return _rate_limiter
