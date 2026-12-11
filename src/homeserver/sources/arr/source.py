from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx

from homeserver.sources.arr.client import (
    ArrService,
    fetch_calendar,
    fetch_health,
    fetch_inventory,
    fetch_queue,
)
from homeserver.sources.base import Record, error_text

PAST_DAYS = 7  # arrived items kept in view
AHEAD_DAYS = 14
INVENTORY_EVERY = timedelta(hours=24)
_LEVELS = {"notice": 1, "warning": 2, "error": 3}


class ArrSource:
    """Sonarr/Radarr calendar, queue and health, one set of records per configured service.

    Records: `calendar` per item (`sonarr:<id>`), one `queue` and one `health` snapshot per service.
    An unreachable service never raises: it gets a `health` record with state `unreachable` and its
    error goes to `partial_error`. Once a day (and on the first run) each service also yields one
    `inventory` record per movie/series (`radarr:<id>`): size in bytes, added date, tag ids and
    TMDB/IMDb/TVDB ids for joining. An inventory failure is reported but keeps the other records.
    Without any configured service the status reads `unconfigured`.
    """

    name = "arr"

    def __init__(
        self,
        services: list[ArrService],
        interval_minutes: int,
        max_age_minutes: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._services = services
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now
        self.partial_error: str | None = None
        self._inventory_at: dict[str, datetime] = {}

    async def _fetch_service(self, client: httpx.AsyncClient, svc: ArrService) -> list[Record]:
        now = self._now()
        start = (now - timedelta(days=PAST_DAYS)).date()
        end = (now + timedelta(days=AHEAD_DAYS)).date()
        calendar = await fetch_calendar(client, svc, start, end)
        queue = await fetch_queue(client, svc)
        health = await fetch_health(client, svc)
        records = [
            Record(
                source=self.name,
                kind="calendar",
                external_id=f"{svc.kind}:{c.item_id}",
                payload={
                    "service": svc.kind,
                    "title": c.title,
                    "subtitle": c.subtitle,
                    "release": c.release.isoformat() if c.release else None,
                    "state": c.state,
                    "year": c.year,
                    "tmdb_id": c.tmdb_id,
                    "file_added": c.file_added.isoformat() if c.file_added else None,
                },
                observed_at=c.release or now,
            )
            for c in calendar
        ]
        records.append(
            Record(
                source=self.name,
                kind="queue",
                external_id=svc.kind,
                payload={
                    "service": svc.kind,
                    "items": [
                        {
                            "title": q.title,
                            "status": q.status,
                            "progress": q.progress,
                            "timeleft": q.timeleft,
                        }
                        for q in queue
                    ],
                },
                observed_at=now,
            )
        )
        worst = max((h.level for h in health), key=lambda lv: _LEVELS.get(lv, 2), default="ok")
        records.append(
            Record(
                source=self.name,
                kind="health",
                external_id=svc.kind,
                payload={
                    "service": svc.kind,
                    "state": worst,
                    "issues": [
                        {"level": h.level, "source": h.source, "message": h.message} for h in health
                    ],
                },
                observed_at=now,
            )
        )
        records.extend(await self._inventory(client, svc, now))
        return records

    async def _inventory(
        self, client: httpx.AsyncClient, svc: ArrService, now: datetime
    ) -> list[Record]:
        last = self._inventory_at.get(svc.kind)
        if last is not None and now - last < INVENTORY_EVERY:
            return []
        items = await fetch_inventory(client, svc)
        self._inventory_at[svc.kind] = now
        return [
            Record(
                source=self.name,
                kind="inventory",
                external_id=f"{svc.kind}:{i.item_id}",
                payload={
                    "service": svc.kind,
                    "title": i.title,
                    "size_bytes": i.size_bytes,
                    "added": i.added.isoformat() if i.added else None,
                    "tags": list(i.tags),
                    "tmdb_id": i.tmdb_id,
                    "imdb_id": i.imdb_id,
                    "tvdb_id": i.tvdb_id,
                },
                observed_at=now,
            )
            for i in items
        ]

    async def fetch(self) -> list[Record]:
        if not self._services:
            self.partial_error = "unconfigured"
            return []
        now = self._now()
        records: list[Record] = []
        problems: list[str] = []
        async with httpx.AsyncClient() as client:
            for svc in self._services:
                try:
                    records.extend(await self._fetch_service(client, svc))
                except Exception as exc:
                    problems.append(f"{svc.kind}: {error_text(exc)}")
                    records.append(
                        Record(
                            source=self.name,
                            kind="health",
                            external_id=svc.kind,
                            payload={
                                "service": svc.kind,
                                "state": "unreachable",
                                "issues": [],
                            },
                            observed_at=now,
                        )
                    )
        self.partial_error = "; ".join(problems) if problems else None
        return records
