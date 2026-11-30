import httpx

from homeserver.sources.base import Record
from homeserver.sources.space_weather.client import TIMEOUT_SECONDS, fetch_kp


class SpaceWeatherSource:
    """NOAA planetary Kp index: observed, estimated and predicted values per 3-hour slot.

    A slot keeps its external id (its start time), so a later fetch turns a predicted value into
    the observed one. A failed fetch raises and leaves the stored records untouched.
    """

    name = "space_weather"

    def __init__(self, interval_minutes: int, max_age_minutes: int) -> None:
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    async def fetch(self) -> list[Record]:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            slots = await fetch_kp(client)
        return [
            Record(
                source=self.name,
                kind="kp",
                external_id=s.time.isoformat(),
                payload={"kp": s.kp, "status": s.status, "noaa_scale": s.noaa_scale},
                observed_at=s.time,
            )
            for s in slots
        ]
