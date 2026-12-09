from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol

from homeserver.sources.base import Record
from homeserver.sources.meter.client import LOCAL_TZ, Charges, MeterDay

# Each poll asks for this many recent days again: Eloverblik delivers a day late and may revise
# recent days (estimated readings replaced by measured ones). Records are keyed by day, so the
# overlap is an update, never a duplicate.
RECENT_DAYS = 10
BACKFILL_MAX_DAYS = 730
BACKFILL_CHUNK_DAYS = 180
UNCONFIGURED = (
    "unconfigured: set HOMESERVER_ELOVERBLIK_REFRESH_TOKEN and HOMESERVER_ELOVERBLIK_METERING_POINT"
)


class MeterApi(Protocol):
    async def fetch_time_series(self, first: date, last: date) -> list[MeterDay]: ...

    async def fetch_charges(self) -> Charges: ...


class MeterSource:
    """Daily electricity use from the smart meter via Eloverblik: one record per local day
    (`meter_day`, 24 hourly kWh) and one `meter_charges` snapshot (tariffs, subscriptions, fees).

    Without a client (secrets missing) it idles and reports `unconfigured`. Errors propagate so
    the run is recorded as failed and the source goes stale.
    """

    name = "meter"
    partial_error: str | None = None

    def __init__(
        self,
        client: MeterApi | None,
        interval_minutes: int,
        max_age_minutes: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._client = client
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now

    def _yesterday(self) -> date:
        return self._now().astimezone(LOCAL_TZ).date() - timedelta(days=1)

    def _day_record(self, d: MeterDay) -> Record:
        return Record(
            source=self.name,
            kind="meter_day",
            external_id=d.day.isoformat(),
            payload={
                "day": d.day.isoformat(),
                "kwh": d.kwh,
                "quality": d.quality,
                "total_kwh": round(sum(d.kwh), 3),
            },
            observed_at=datetime.combine(d.day, time.min, LOCAL_TZ),
        )

    def _charges_record(self, charges: Charges) -> Record:
        return Record(
            source=self.name,
            kind="meter_charges",
            external_id="current",
            payload={
                "tariffs": [{"name": t.name, "hourly": t.hourly} for t in charges.tariffs],
                "subscriptions": [{"name": f.name, "dkk": f.dkk} for f in charges.subscriptions],
                "fees": [{"name": f.name, "dkk": f.dkk} for f in charges.fees],
            },
            observed_at=self._now(),
        )

    async def fetch(self) -> list[Record]:
        if self._client is None:
            self.partial_error = UNCONFIGURED
            return []
        last = self._yesterday()
        days = await self._client.fetch_time_series(last - timedelta(days=RECENT_DAYS - 1), last)
        charges = await self._client.fetch_charges()
        return [*(self._day_record(d) for d in days), self._charges_record(charges)]

    async def backfill(self, start: datetime, end: datetime) -> list[Record]:
        """Days in [start, end), at most two years back and never today, in chunks."""
        if self._client is None:
            return []
        last = min(end.astimezone(LOCAL_TZ).date() - timedelta(days=1), self._yesterday())
        first = max(
            start.astimezone(LOCAL_TZ).date(),
            self._yesterday() - timedelta(days=BACKFILL_MAX_DAYS - 1),
        )
        records: list[Record] = []
        chunk_first = first
        while chunk_first <= last:
            chunk_last = min(last, chunk_first + timedelta(days=BACKFILL_CHUNK_DAYS - 1))
            days = await self._client.fetch_time_series(chunk_first, chunk_last)
            records.extend(self._day_record(d) for d in days)
            chunk_first = chunk_last + timedelta(days=1)
        return records
