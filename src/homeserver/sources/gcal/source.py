import asyncio
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime

import httpx

from homeserver.sources.base import Record
from homeserver.sources.gcal.backfill import history_record
from homeserver.sources.gcal.client import (
    BACKFILL_MAX_PAGES,
    TIMEOUT_SECONDS,
    GcalFetchError,
    fetch_events,
    refresh_access_token,
)

SNAPSHOT_KIND = "event_snapshot"
DAYS_AHEAD = 14


class GcalSource:
    """Stores the upcoming calendar events as one snapshot record per fetch.

    A cancelled or deleted event simply is not in the next snapshot (Google omits cancelled
    events when recurring events are expanded), so the latest snapshot is always the current
    schedule while older snapshots stay as history. Until the one-time consent has stored a
    refresh token the source does nothing and records no error.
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
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._get_refresh_token = get_refresh_token
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now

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
        return [
            Record(
                source=self.name,
                kind=SNAPSHOT_KIND,
                external_id=observed_at.isoformat(),
                payload={"events": [asdict(e) for e in events]},
                observed_at=observed_at,
            )
        ]
