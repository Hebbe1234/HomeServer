"""Stores auth events (no secrets, no headers) so Grafana can chart failed logins and denials.

Recording must never break or slow a request: failures are swallowed and logged, and a global cap
per minute stops a scanner from filling the database. Old rows are pruned at most once an hour.
"""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from homeserver.store.db import OpenRepo

log = logging.getLogger("homeserver.auth")

MAX_PER_MINUTE = 120
KEEP = timedelta(days=90)
PRUNE_EVERY = timedelta(hours=1)


class AuthEventRecorder:
    def __init__(self, open_repo: Callable[[], OpenRepo]) -> None:
        self._open_repo = open_repo
        self._minute: datetime | None = None
        self._count = 0
        self._pruned_at: datetime | None = None

    def record(
        self,
        now: datetime,
        event: str,
        client: str,
        *,
        path: str | None = None,
        reason: str | None = None,
        status: int | None = None,
        proxied: bool = False,
    ) -> bool:
        minute = now.replace(second=0, microsecond=0)
        if minute != self._minute:
            self._minute, self._count = minute, 0
        if self._count >= MAX_PER_MINUTE:
            return False
        self._count += 1
        try:
            with self._open_repo()() as repo:
                repo.add_auth_event(
                    at=now,
                    event=event,
                    client=client,
                    path=path,
                    reason=reason,
                    status=status,
                    proxied=proxied,
                )
                if self._pruned_at is None or now - self._pruned_at >= PRUNE_EVERY:
                    repo.prune_auth_events(now - KEEP)
                    self._pruned_at = now
                repo.session.commit()
        except Exception:
            log.warning("auth_event_not_stored event=%s", event, exc_info=True)
            return False
        return True
