import httpx

from homeserver.sources.base import Record
from homeserver.sources.weather.client import TIMEOUT_SECONDS, fetch_current


class WeatherSource:
    name = "weather"

    def __init__(self, lat: float, lon: float, interval_minutes: int, max_age_minutes: int) -> None:
        self._lat = lat
        self._lon = lon
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes

    async def fetch(self) -> list[Record]:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            obs = await fetch_current(client, self._lat, self._lon)
        return [
            Record(
                source=self.name,
                kind="current",
                external_id=obs.observed_at.isoformat(),
                payload={
                    "temperature_c": obs.temperature_c,
                    "wind_kmh": obs.wind_kmh,
                    "weather_code": obs.weather_code,
                },
                observed_at=obs.observed_at,
            )
        ]
