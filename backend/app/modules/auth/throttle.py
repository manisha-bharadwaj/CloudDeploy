"""In-process login throttling.

The throttle is intentionally simple and process-local. It protects a single
CloudDeploy installation from repeated password guessing; a multi-process or
multi-host deployment would need shared state instead.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from app.core.config import get_settings


class TooManyLoginAttemptsError(Exception):
    """Raised when too many failed login attempts were recorded for a key."""


@dataclass
class _AttemptState:
    failures: int = 0
    locked_until: float = 0.0
    last_seen: float = 0.0


class LoginThrottle:
    """Track failed login attempts per key and lock the key out temporarily."""

    def __init__(
        self,
        max_attempts: int,
        lockout_seconds: int,
        *,
        entry_ttl_seconds: int | None = None,
        max_entries: int = 10_000,
    ) -> None:
        self._max_attempts = max_attempts
        self._lockout_seconds = lockout_seconds
        self._entry_ttl_seconds = (
            entry_ttl_seconds if entry_ttl_seconds is not None else max(lockout_seconds * 2, 600)
        )
        self._max_entries = max_entries
        self._attempts: dict[str, _AttemptState] = {}
        self._lock = threading.Lock()

    def _evict_stale(self, now: float, *, enforce_cap: bool) -> None:
        expired = [
            key
            for key, state in self._attempts.items()
            if state.locked_until <= now and (now - state.last_seen) >= self._entry_ttl_seconds
        ]
        for key in expired:
            self._attempts.pop(key, None)

        if enforce_cap and len(self._attempts) >= self._max_entries:
            # Prefer evicting unlocked entries with the oldest activity first.
            removable = sorted(
                self._attempts.items(),
                key=lambda item: (item[1].locked_until > now, item[1].last_seen),
            )
            overflow = len(self._attempts) - self._max_entries + 1
            for key, _ in removable[:overflow]:
                self._attempts.pop(key, None)

    def check(self, key: str) -> None:
        """Raise TooManyLoginAttemptsError when the key is currently locked out."""
        now = time.monotonic()
        with self._lock:
            self._evict_stale(now, enforce_cap=False)
            state = self._attempts.get(key)
            if state is not None and state.locked_until > now:
                raise TooManyLoginAttemptsError(
                    "Too many failed login attempts. Try again later."
                )

    def record_failure(self, key: str) -> None:
        """Record a failed attempt and lock the key out when the limit is hit."""
        now = time.monotonic()
        with self._lock:
            state = self._attempts.get(key)
            self._evict_stale(now, enforce_cap=state is None)
            state = self._attempts.get(key)
            if state is None:
                state = _AttemptState(last_seen=now)
                self._attempts[key] = state
            state.last_seen = now
            state.failures += 1
            if state.failures >= self._max_attempts:
                state.locked_until = now + self._lockout_seconds
                state.failures = 0

    def reset(self, key: str) -> None:
        """Clear the failure history for a key after a successful login."""
        with self._lock:
            self._attempts.pop(key, None)


_throttle: LoginThrottle | None = None
_throttle_lock = threading.Lock()


def get_throttle() -> LoginThrottle:
    """Return the process-wide login throttle."""
    global _throttle
    if _throttle is None:
        with _throttle_lock:
            if _throttle is None:
                settings = get_settings()
                _throttle = LoginThrottle(
                    max_attempts=settings.login_max_attempts,
                    lockout_seconds=settings.login_lockout_seconds,
                )
    return _throttle
