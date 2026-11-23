from datetime import UTC, datetime, timedelta, timezone

from homeserver.core.config import Settings
from homeserver.queries import SourceStatusResult, get_current_weather, get_source_statuses
from homeserver.sources.base import Record, SourceStatus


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


class StatusRepo:
    def __init__(self, statuses: dict[str, SourceStatus]) -> None:
        self._statuses = statuses

    def get_status(self, source: str) -> SourceStatus | None:
        return self._statuses.get(source)


class StubSource:
    def __init__(self, name: str, max_age_minutes: int = 45) -> None:
        self.name = name
        self.interval_minutes = 15
        self.max_age_minutes = max_age_minutes

    async def fetch(self) -> list[Record]:
        return []


NOW = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)


def statuses_for(
    repo_statuses: dict[str, SourceStatus], *sources: StubSource
) -> list[SourceStatusResult]:
    return get_source_statuses(StatusRepo(repo_statuses), FixedClock(NOW), sources)  # type: ignore[arg-type]


def test_never_run_source_is_stale_with_no_timestamps() -> None:
    [s] = statuses_for({}, StubSource("weather"))

    assert s == SourceStatusResult("weather", None, None, None, True)


def test_recent_success_is_not_stale() -> None:
    ok = SourceStatus("weather", NOW - timedelta(minutes=10), None, NOW - timedelta(minutes=10))

    [s] = statuses_for({"weather": ok}, StubSource("weather"))

    assert s.stale is False
    assert s.last_success == NOW - timedelta(minutes=10)


def test_old_success_is_stale_using_the_sources_own_max_age() -> None:
    old = SourceStatus("a", NOW - timedelta(minutes=60), None, NOW - timedelta(minutes=5))

    short, long = statuses_for({"a": old, "b": old}, StubSource("a", 45), StubSource("b", 120))

    assert short.stale is True
    assert long.stale is False


def test_failing_but_recent_success_is_not_stale_and_shows_error() -> None:
    st = SourceStatus("weather", NOW - timedelta(minutes=20), "boom", NOW - timedelta(minutes=1))

    [s] = statuses_for({"weather": st}, StubSource("weather"))

    assert s.stale is False
    assert s.last_error == "boom"
    assert s.last_attempt == NOW - timedelta(minutes=1)


def test_failing_and_never_succeeded_is_stale() -> None:
    st = SourceStatus("weather", None, "boom", NOW - timedelta(minutes=1))

    [s] = statuses_for({"weather": st}, StubSource("weather"))

    assert s.stale is True


def test_status_timestamps_are_normalised_to_utc() -> None:
    plus2 = timezone(timedelta(hours=2))
    st = SourceStatus("weather", NOW.astimezone(plus2), None, NOW.astimezone(plus2))

    [s] = statuses_for({"weather": st}, StubSource("weather"))

    assert s.last_success is not None and s.last_success.tzinfo is UTC
    assert s.last_attempt is not None and s.last_attempt.tzinfo is UTC
