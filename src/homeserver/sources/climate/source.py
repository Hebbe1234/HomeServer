from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

import httpx

from homeserver.sources.base import Record
from homeserver.sources.climate.client import TIMEOUT_SECONDS, fetch_daily
from homeserver.store.db import OpenRepo

REFRESH_AFTER = timedelta(days=365)


class ClimateSource:
    """Daily climate of the base years (default 1991-2020), the yardstick for "unusual" days.

    One request fills the `climate_daily` table. Later runs do nothing while the table covers the
    base years and the last fetch is under a year old; a failed fetch raises, so the status goes
    stale and the next day's run tries again.
    """

    name = "climate"
    replayable = True  # history can always be asked for again

    def __init__(
        self,
        lat: float,
        lon: float,
        timezone: str,
        base_years: tuple[int, int],
        interval_minutes: int,
        max_age_minutes: int,
        open_repo: OpenRepo,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._lat = lat
        self._lon = lon
        self._timezone = timezone
        self._years = base_years
        self._open_repo = open_repo
        self._now = now
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    def _up_to_date(self) -> bool:
        start, end = self._years
        with self._open_repo() as repo:
            coverage = repo.climate_coverage()
            last = repo.latest_record(self.name, "archive")
        if coverage is None or last is None:
            return False
        first_day, last_day = coverage
        # The archive may lack a few days at the edges; the year boundaries are close enough.
        if first_day > date(start, 1, 10) or last_day < date(end, 12, 22):
            return False
        return self._now() - last.observed_at < REFRESH_AFTER

    async def fetch(self) -> list[Record]:
        if self._up_to_date():
            return []
        start, end = self._years
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            days = await fetch_daily(client, self._lat, self._lon, self._timezone, start, end)
        with self._open_repo() as repo:
            repo.upsert_climate_days([(d.day, d.temp_mean, d.precip_sum) for d in days])
            repo.session.commit()
        now = self._now()
        return [
            Record(
                source=self.name,
                kind="archive",
                external_id=f"{start}-{end}",
                payload={"base_years": f"{start}-{end}", "days": len(days)},
                observed_at=now,
            )
        ]
