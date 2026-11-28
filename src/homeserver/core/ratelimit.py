"""Failure counter with lockout, per key (the client address). In memory: a restart clears it."""

from collections import deque
from datetime import datetime, timedelta

MAX_KEYS = 10_000


class FailureLimiter:
    """`max_failures` failures within `window` lock the key out for `lockout`."""

    def __init__(
        self,
        max_failures: int = 10,
        window: timedelta = timedelta(minutes=5),
        lockout: timedelta = timedelta(minutes=15),
    ) -> None:
        self._max = max_failures
        self._window = window
        self._lockout = lockout
        self._failures: dict[str, deque[datetime]] = {}
        self._locked_until: dict[str, datetime] = {}

    def locked_for(self, key: str, now: datetime) -> timedelta | None:
        until = self._locked_until.get(key)
        if until is None:
            return None
        if until <= now:
            del self._locked_until[key]
            self._failures.pop(key, None)
            return None
        return until - now

    def record_failure(self, key: str, now: datetime) -> bool:
        """Count a failure; True when this one started a lockout."""
        if len(self._failures) >= MAX_KEYS and key not in self._failures:
            self._failures.clear()  # bounded memory beats perfect accounting under attack
        recent = self._failures.setdefault(key, deque())
        recent.append(now)
        while recent and now - recent[0] > self._window:
            recent.popleft()
        if len(recent) >= self._max:
            self._locked_until[key] = now + self._lockout
            recent.clear()
            return True
        return False

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)
        self._locked_until.pop(key, None)
