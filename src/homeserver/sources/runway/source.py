import asyncio

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.runway import runway
from homeserver.sources.base import Record
from homeserver.store.db import OpenRepo

KIND = "days_left"


class RunwaySource:
    """Hourly snapshot of the runway: one record per expirable whose days left are known.

    The live answer is GET /runway and the MCP tool get_runway; this only keeps the history so
    Grafana can chart it. Unknown items (days_left null) are skipped, and so are subscription
    charges: their name holds a payee, which must not reach the history Grafana reads.
    """

    name = "runway"

    def __init__(
        self,
        settings: Settings,
        open_repo: OpenRepo,
        clock: Clock,
        interval_minutes: int,
        max_age_minutes: int,
    ) -> None:
        self._settings = settings
        self._open_repo = open_repo
        self._clock = clock
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    def _snapshot(self) -> list[Record]:
        at = self._clock.now()
        with self._open_repo() as repo:
            items = runway(repo, self._settings, self._clock)
        return [
            Record(
                source=self.name,
                kind=KIND,
                external_id=f"{i.name}|{at.isoformat()}",
                payload={"name": i.name, "days_left": i.days_left},
                observed_at=at,
            )
            for i in items
            if i.days_left is not None and not i.name.endswith(" charges")
        ]

    async def fetch(self) -> list[Record]:
        # The TLS handshake and database reads block: keep them off the event loop.
        return await asyncio.to_thread(self._snapshot)
