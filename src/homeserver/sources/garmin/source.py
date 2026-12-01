"""Garmin source: activities and daily summaries, backfilled gradually, then incremental.

Records live in the generic `records` table (kind `activity`, external id = Garmin activity id;
kind `daily_summary`, external id = the local day), so upserts keep one row per activity/day
and the history builds up. The first run fetches the last 365 days of activities in one call;
daily summaries cost two Garmin calls each, so at most DAILY_BATCH of them are fetched per run
(today, yesterday, then the newest days still missing) and the year fills in over a few runs.
A 429 after some progress keeps what was fetched; with no progress (and for auth errors) the run
fails, so the breakage shows on the stale-data surface.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from homeserver.sources.base import Record
from homeserver.sources.garmin.client import Activity, DailySummary, GarminRateLimitError

log = logging.getLogger(__name__)

SOURCE = "garmin"
KIND_ACTIVITY = "activity"
KIND_DAILY = "daily_summary"
BACKFILL_DAYS = 365
INCREMENTAL_ACTIVITY_DAYS = 7
DAILY_BATCH = 20


@dataclass(frozen=True)
class Known:
    """What is already stored: whether any activity exists and which days have a summary."""

    has_activities: bool
    days: set[str]


class GarminApi(Protocol):
    def fetch_activities(self, start: str, end: str) -> list[Activity]: ...

    def fetch_daily(self, day: str) -> DailySummary: ...


class GarminSource:
    name = SOURCE

    def __init__(
        self,
        client: GarminApi,
        known: Callable[[], Known],
        tz: ZoneInfo,
        interval_minutes: int,
        max_age_minutes: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._client = client
        self._known = known
        self._tz = tz
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now

    async def fetch(self) -> list[Record]:
        known = await asyncio.to_thread(self._known)
        today = self._now().astimezone(self._tz).date()
        days = _days_to_fetch(today, known.days)
        window = INCREMENTAL_ACTIVITY_DAYS if known.has_activities else BACKFILL_DAYS
        start = (today - timedelta(days=window)).isoformat()

        records: list[Record] = []
        activities = await asyncio.to_thread(
            self._client.fetch_activities, start, today.isoformat()
        )
        records.extend(self._activity_record(a) for a in activities)
        for day in days:
            try:
                summary = await asyncio.to_thread(self._client.fetch_daily, day)
            except GarminRateLimitError:
                log.warning(
                    "garmin rate limit hit; keeping %d records, rest next run", len(records)
                )
                break
            records.append(self._daily_record(summary))
        return records

    async def backfill(self, start: datetime, end: datetime) -> list[Record]:
        """Activities and daily summaries for the local days in [start, end) (the gap healer).

        Unlike `fetch` this is not capped per run; a rate limit ends it with what was fetched,
        and the days still without a record are tried again the next night.
        """
        first = start.astimezone(self._tz).date()
        last = (end.astimezone(self._tz) - timedelta(microseconds=1)).date()
        records: list[Record] = []
        activities = await asyncio.to_thread(
            self._client.fetch_activities, first.isoformat(), last.isoformat()
        )
        records.extend(self._activity_record(a) for a in activities)
        day = first
        while day <= last:
            try:
                summary = await asyncio.to_thread(self._client.fetch_daily, day.isoformat())
            except GarminRateLimitError:
                if not records:
                    raise
                log.warning("garmin rate limit hit; keeping %d backfilled records", len(records))
                break
            records.append(self._daily_record(summary))
            day += timedelta(days=1)
        return records

    def _activity_record(self, a: Activity) -> Record:
        started = datetime.fromisoformat(a.start_local).replace(tzinfo=self._tz)
        return Record(SOURCE, KIND_ACTIVITY, str(a.id), asdict(a), started)

    def _daily_record(self, d: DailySummary) -> Record:
        midnight = datetime.combine(date.fromisoformat(d.day), time.min, tzinfo=self._tz)
        return Record(SOURCE, KIND_DAILY, d.day, asdict(d), midnight)


def _days_to_fetch(today: date, have: set[str]) -> list[str]:
    """Today and yesterday (always refreshed), then the newest missing days, DAILY_BATCH in all."""
    wanted = [(today - timedelta(days=i)).isoformat() for i in range(2)]
    for i in range(2, BACKFILL_DAYS + 1):
        if len(wanted) >= DAILY_BATCH:
            break
        day = (today - timedelta(days=i)).isoformat()
        if day not in have:
            wanted.append(day)
    return wanted
