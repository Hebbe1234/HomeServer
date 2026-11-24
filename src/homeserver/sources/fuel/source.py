from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import httpx

from homeserver.sources.base import Record
from homeserver.sources.fuel.client import TIMEOUT_SECONDS, fetch_price


class FuelSource:
    name = "fuel"

    def __init__(
        self, station_id: int, tz: ZoneInfo, interval_minutes: int, max_age_minutes: int
    ) -> None:
        self._station_id = station_id
        self._tz = tz
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    async def fetch(self) -> list[Record]:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            price = await fetch_price(client, self._station_id)
        now = datetime.now(UTC)
        # One record per home-zone day: later fetches the same day overwrite it, so the stored
        # history is each day's last price.
        return [
            Record(
                source=self.name,
                kind="petrol_price",
                external_id=f"{price.station_id}-{now.astimezone(self._tz).date()}",
                payload={
                    "station_id": price.station_id,
                    "label": price.label,
                    "dkk_per_liter": price.dkk_per_liter,
                },
                observed_at=now,
            )
        ]
