from datetime import UTC, datetime, timedelta

import httpx

from homeserver.sources.base import Record
from homeserver.sources.electricity.client import TIMEOUT_SECONDS, PricePoint, fetch_prices


class ElectricitySource:
    name = "electricity"

    def __init__(self, area: str, interval_minutes: int, max_age_minutes: int) -> None:
        self._area = area
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    async def backfill(self, start: datetime, end: datetime) -> list[Record]:
        """Prices for [start, end): the price API serves history. Chunked to stay under its
        record limit (15-minute prices)."""
        records: list[Record] = []
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            chunk_start = start
            while chunk_start < end:
                chunk_end = min(end, chunk_start + timedelta(days=7))
                points = await fetch_prices(client, self._area, chunk_start, chunk_end)
                records.extend(self._record(p) for p in points)
                chunk_start = chunk_end
        return records

    def _record(self, p: PricePoint) -> Record:
        return Record(
            source=self.name,
            kind="spot_price",
            external_id=p.hour_start.isoformat(),
            payload={"area": self._area, "dkk_per_kwh": p.dkk_per_kwh},
            observed_at=p.hour_start,
        )

    async def fetch(self) -> list[Record]:
        # Today and tomorrow (UTC days). Tomorrow is published ~13:00 CET, so it may be empty.
        start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            points = await fetch_prices(client, self._area, start, start + timedelta(days=2))
        return [self._record(p) for p in points]
