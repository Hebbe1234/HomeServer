"""The detour price source (#1553): the extra drive home for each errand place, once a day.

Runs every 30 minutes but only does anything in the work-to-home commute window (15:00-17:30 on
a work day). For every open errand task that names a known place and has no `detour` record yet
today it asks TomTom once; the record is the cache, so the budget is one request pair per place
per day. A TomTom failure skips that place (nothing is shown for it); the next run retries.
"""

import asyncio
import logging
from datetime import timedelta
from zoneinfo import ZoneInfo

import httpx

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.detour_today import KIND, SOURCE, ErrandPlace, errand_places, is_work_day, record_id
from homeserver.sources.base import Record
from homeserver.sources.commute.client import TIMEOUT_SECONDS, CommuteFetchError
from homeserver.sources.commute.source import commute_direction
from homeserver.sources.commute.windows import WORK_TO_HOME, parse_windows
from homeserver.sources.detour.rule import fetch_detour
from homeserver.store.db import OpenRepo

logger = logging.getLogger(__name__)


class DetourSource:
    name = SOURCE
    replayable = False  # the traffic of a past afternoon cannot be asked for again

    def __init__(
        self,
        settings: Settings,
        api_key: str,
        home: str,
        work: str,
        open_repo: OpenRepo,
        clock: Clock,
        interval_minutes: int,
        max_age_minutes: int,
    ) -> None:
        self._home = home
        self._work = work
        self._tz = ZoneInfo(settings.timezone)
        self._windows = parse_windows(settings.commute_windows)
        self._settings = settings
        self._api_key = api_key
        self._open_repo = open_repo
        self._clock = clock
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    def _pending(self) -> list[ErrandPlace]:
        """Errand places without a detour record today; empty outside the window or work day."""
        now = self._clock.now()
        if commute_direction(now, self._tz, self._windows) != WORK_TO_HOME:
            return []
        day = now.astimezone(self._tz).date()
        with self._open_repo() as repo:
            if not is_work_day(repo, day):
                return []
            since = now - timedelta(days=1)
            cached = {r.external_id for r in repo.list_records(SOURCE, KIND, since)}
            return [
                e
                for e in errand_places(repo, self._settings, self._clock)
                if record_id(day, e.norm_name) not in cached
            ]

    async def fetch(self) -> list[Record]:
        pending = await asyncio.to_thread(self._pending)
        if not pending:
            return []
        now = self._clock.now()
        day = now.astimezone(self._tz).date()
        records: list[Record] = []
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            for errand in pending:
                waypoint = f"{errand.place.lat},{errand.place.lon}"
                try:
                    detour = await fetch_detour(
                        client, self._api_key, self._work, self._home, waypoint
                    )
                except CommuteFetchError as exc:
                    logger.warning("detour: %s skipped: %s", errand.norm_name, exc)
                    continue
                records.append(
                    Record(
                        source=SOURCE,
                        kind=KIND,
                        external_id=record_id(day, errand.norm_name),
                        payload={
                            "day": day.isoformat(),
                            "place": errand.norm_name,
                            "extra_seconds": detour.extra_seconds,
                            "extra_metres": detour.extra_metres,
                        },
                        observed_at=now,
                    )
                )
        return records
