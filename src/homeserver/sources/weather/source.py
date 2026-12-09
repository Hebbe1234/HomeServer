from typing import Any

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
        payload: dict[str, Any] = {
            "temperature_c": obs.temperature_c,
            "wind_kmh": obs.wind_kmh,
            "weather_code": obs.weather_code,
        }
        if obs.cloud_cover_pct is not None:
            payload["cloud_cover_pct"] = obs.cloud_cover_pct
        if obs.cloud_hours:
            payload["cloud_hours"] = [{"time": t, "pct": v} for t, v in obs.cloud_hours]
        if obs.sun_hours:
            payload["sun_hours"] = [
                {"time": t, "dni": dni, "direct": direct, "sunshine_s": sunshine}
                for t, dni, direct, sunshine in obs.sun_hours
            ]
        if obs.daily:
            payload["daily"] = [
                {
                    "date": d.day,
                    "sunrise": d.sunrise.isoformat(),
                    "sunset": d.sunset.isoformat(),
                    "daylight_seconds": d.daylight_seconds,
                }
                for d in obs.daily
            ]
        return [
            Record(
                source=self.name,
                kind="current",
                external_id=obs.observed_at.isoformat(),
                payload=payload,
                observed_at=obs.observed_at,
            )
        ]
