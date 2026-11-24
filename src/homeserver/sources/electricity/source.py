from datetime import UTC, datetime, timedelta

import httpx

from homeserver.sources.base import Record
from homeserver.sources.electricity.client import TIMEOUT_SECONDS, fetch_prices


class ElectricitySource:
    name = "electricity"

    def __init__(self, area: str, interval_minutes: int, max_age_minutes: int) -> None:
        self._area = area
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    async def fetch(self) -> list[Record]:
        # Today and tomorrow (UTC days). Tomorrow is published ~13:00 CET, so it may be empty.
        start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            points = await fetch_prices(client, self._area, start, start + timedelta(days=2))
        return [
            Record(
                source=self.name,
                kind="spot_price",
                external_id=p.hour_start.isoformat(),
                payload={"area": self._area, "dkk_per_kwh": p.dkk_per_kwh},
                observed_at=p.hour_start,
            )
            for p in points
        ]
