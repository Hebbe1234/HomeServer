"""Test helpers shared by unit and integration tests."""

from datetime import UTC, datetime, timedelta
from typing import Any

T0 = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)


class FixedClock:
    """A Clock that stands still until `advance` is called."""

    def __init__(self, now: datetime = T0) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        self._now += delta


def open_meteo_payload(time: str = "2026-11-22T10:00", temp: float = 7.4) -> dict[str, Any]:
    """An Open-Meteo `current` response body."""
    return {
        "current": {
            "time": time,
            "temperature_2m": temp,
            "weather_code": 3,
            "wind_speed_10m": 12.6,
        }
    }
