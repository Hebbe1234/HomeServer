from datetime import UTC, datetime, timedelta, timezone

from homeserver.core.config import Settings
from homeserver.queries import get_current_weather
from homeserver.sources.base import Record


class StubRepo:
    def __init__(self, record: Record) -> None:
        self._record = record

    def latest_record(self, source: str, kind: str) -> Record | None:
        return self._record


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


def test_as_of_is_normalised_to_utc_for_non_utc_observation() -> None:
    # 12:00+02:00 is 10:00 UTC; a DB session timezone could hand back this form.
    observed = datetime(2026, 11, 22, 12, 0, tzinfo=timezone(timedelta(hours=2)))
    record = Record(
        "weather",
        "current",
        "x",
        {"temperature_c": 1.0, "wind_kmh": 2.0, "weather_code": 3},
        observed,
    )
    settings = Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)
    now = datetime(2026, 11, 22, 10, 5, tzinfo=UTC)

    result = get_current_weather(StubRepo(record), settings, FixedClock(now))  # type: ignore[arg-type]

    assert result is not None
    assert result.as_of == datetime(2026, 11, 22, 10, 0, tzinfo=UTC)
    assert result.as_of.utcoffset() == timedelta(0)
    assert result.as_of.tzinfo is UTC
    assert result.stale is False
