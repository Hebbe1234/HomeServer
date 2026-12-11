import asyncio
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta

import httpx

from homeserver.sources.base import Record
from homeserver.sources.gcal.backfill import history_record
from homeserver.sources.gcal.client import (
    BACKFILL_MAX_PAGES,
    TIMEOUT_SECONDS,
    GcalFetchError,
    GcalSeriesInstance,
    fetch_events,
    fetch_series_instances,
    refresh_access_token,
)

SNAPSHOT_KIND = "event_snapshot"
DAYS_AHEAD = 14
SERIES_KIND = "series_instance"
SERIES_INTERVAL = timedelta(days=1)


class GcalSource:
    """Stores the upcoming calendar events as one snapshot record per fetch.

    A cancelled or deleted event simply is not in the next snapshot (Google omits cancelled
    events when recurring events are expanded), so the latest snapshot is always the current
    schedule while older snapshots stay as history. Until the one-time consent has stored a
    refresh token the source does nothing and records no error.

    At most once a day it also emits one `series_instance` record per instance of a recurring
    series in the last `series_window_days` days, with its status (cancelled, moved or
    confirmed). That is a separate, idempotent history (keyed by the instance's event id) and
    leaves the live snapshot untouched.
    """

    name = "gcal"

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        get_refresh_token: Callable[[], str | None],
        interval_minutes: int,
        max_age_minutes: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        series_window_days: int = 56,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._get_refresh_token = get_refresh_token
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now
        self._series_window_days = series_window_days
        self._last_series_at: datetime | None = None

    async def backfill(self, start: datetime, end: datetime) -> list[Record]:
        """Past events starting in [start, end) as idempotent `event_history` records (the gap
        healer); the same paging and upsert key as the one-off `backfill-calendar` command."""
        refresh_token = await asyncio.to_thread(self._get_refresh_token)
        if refresh_token is None:
            raise GcalFetchError("no google refresh token stored; run the consent flow first")
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            access_token = await refresh_access_token(
                client, self._client_id, self._client_secret, refresh_token
            )
            events = await fetch_events(
                client,
                access_token,
                end,
                0,
                time_min=start,
                time_max=end,
                max_pages=BACKFILL_MAX_PAGES,
            )
        return [history_record(e) for e in events]

    async def fetch(self) -> list[Record]:
        # The token lookup hits the synchronous database layer, so keep it off the event loop.
        refresh_token = await asyncio.to_thread(self._get_refresh_token)
        if refresh_token is None:
            return []
        observed_at = self._now()
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            access_token = await refresh_access_token(
                client, self._client_id, self._client_secret, refresh_token
            )
            events = await fetch_events(client, access_token, observed_at, DAYS_AHEAD)
            series_due = (
                self._last_series_at is None
                or observed_at - self._last_series_at >= SERIES_INTERVAL
            )
            instances = (
                await fetch_series_instances(
                    client, access_token, observed_at, self._series_window_days
                )
                if series_due
                else []
            )
        if series_due:
            self._last_series_at = observed_at
        records = [
            Record(
                source=self.name,
                kind=SNAPSHOT_KIND,
                external_id=observed_at.isoformat(),
                payload={"events": [asdict(e) for e in events]},
                observed_at=observed_at,
            )
        ]
        records.extend(_series_record(self.name, i) for i in instances)
        return records


def _series_record(source: str, instance: GcalSeriesInstance) -> Record:
    original = instance.original_start
    if "T" in original:
        observed_at = datetime.fromisoformat(original)
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=UTC)
    else:
        observed_at = datetime.combine(date.fromisoformat(original), time(0), tzinfo=UTC)
    return Record(
        source=source,
        kind=SERIES_KIND,
        external_id=instance.id,
        payload=asdict(instance),
        observed_at=observed_at,
    )
