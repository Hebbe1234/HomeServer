from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from homeserver.core.config import Settings
from homeserver.main import default_registry
from homeserver.sources.commute.client import CommuteFetchError, DriveTime
from homeserver.sources.commute.source import CommuteSource, commute_direction
from homeserver.sources.commute.windows import DEFAULT_WINDOWS_SPEC, parse_windows
from tests.helpers import FixedClock

TZ = ZoneInfo("Europe/Copenhagen")
HOME = "57.0488,9.9217"
WORK = "57.1234,10.0456"


def local(y: int, mo: int, d: int, h: int, mi: int) -> datetime:
    return datetime(y, mo, d, h, mi, tzinfo=TZ).astimezone(UTC)


# 2026-11-23 is a Monday, 2026-11-28 a Saturday.
@pytest.mark.parametrize(
    ("when", "expected"),
    [
        (local(2026, 11, 23, 6, 29), None),
        (local(2026, 11, 23, 6, 30), "home_to_work"),
        (local(2026, 11, 23, 8, 29), "home_to_work"),
        (local(2026, 11, 23, 8, 30), None),
        (local(2026, 11, 23, 12, 0), None),
        (local(2026, 11, 23, 14, 59), None),
        (local(2026, 11, 23, 15, 0), "work_to_home"),
        (local(2026, 11, 23, 17, 29), "work_to_home"),
        (local(2026, 11, 23, 17, 30), None),
        (local(2026, 11, 28, 7, 30), None),
        (local(2026, 11, 29, 16, 0), None),
        # DST ends 2026-10-25 (Sunday); Monday 26th is a normal day on winter time.
        (local(2026, 10, 26, 7, 0), "home_to_work"),
        # DST starts 2026-03-29 (Sunday); Monday 30th on summer time.
        (local(2026, 3, 30, 6, 30), "home_to_work"),
        (local(2026, 3, 30, 6, 29), None),
        # 07:00 UTC is 08:00 local in winter (inside) but 09:00 in summer (outside).
        (datetime(2026, 1, 12, 7, 0, tzinfo=UTC), "home_to_work"),
        (datetime(2026, 7, 13, 7, 0, tzinfo=UTC), None),
    ],
)
def test_direction_by_window(when: datetime, expected: str | None) -> None:
    assert commute_direction(when, TZ) == expected


class FakeFetch:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, str, str]] = []
        self._error = error

    async def __call__(self, api_key: str, origin: str, destination: str) -> DriveTime:
        self.calls.append((api_key, origin, destination))
        if self._error is not None:
            raise self._error
        return DriveTime(travel_seconds=1260, no_traffic_seconds=1080, delay_seconds=180)


def _source(now: datetime, fetch: FakeFetch) -> CommuteSource:
    return CommuteSource("key", HOME, WORK, TZ, 5, 1440, FixedClock(now), fetch)


async def test_weekday_rush_fetches_every_run() -> None:
    for minute in (0, 5, 10, 15):
        fetch = FakeFetch()
        [record] = await _source(local(2026, 11, 23, 7, minute), fetch).fetch()
        assert record.payload["in_window"] is True


@pytest.mark.parametrize(
    ("when", "fetches", "direction"),
    [
        (local(2026, 11, 28, 12, 0), True, "work_to_home"),  # Saturday
        (local(2026, 11, 28, 12, 5), False, None),
        (local(2026, 11, 28, 12, 10), True, "work_to_home"),
        (local(2026, 11, 23, 11, 0), True, "home_to_work"),  # weekday, before 12:00
        (local(2026, 11, 23, 11, 5), False, None),
        (local(2026, 11, 23, 11, 10), True, "home_to_work"),
        (local(2026, 11, 23, 11, 15), False, None),
        (local(2026, 11, 23, 12, 0), True, "work_to_home"),  # from 12:00
        (local(2026, 11, 23, 23, 50), True, "work_to_home"),
        (local(2026, 11, 24, 3, 0), True, "home_to_work"),
        # Runs are not aligned to the clock: one run per 10-minute block still fetches.
        (local(2026, 11, 28, 12, 3), True, "work_to_home"),
        (local(2026, 11, 28, 12, 8), False, None),
    ],
)
async def test_outside_window_every_ten_minutes(
    when: datetime, fetches: bool, direction: str | None
) -> None:
    fetch = FakeFetch()
    records = await _source(when, fetch).fetch()
    assert len(records) == (1 if fetches else 0)
    assert len(fetch.calls) == (1 if fetches else 0)
    if fetches:
        assert records[0].payload["direction"] == direction
        assert records[0].payload["in_window"] is False


def test_parse_windows_default_and_errors() -> None:
    assert parse_windows(DEFAULT_WINDOWS_SPEC) == (
        (time(6, 30), time(8, 30), "home_to_work"),
        (time(15, 0), time(17, 30), "work_to_home"),
    )
    assert parse_windows("") == ()
    for bad in (
        "06:30-08:30",
        "25:00-08:00=home_to_work",
        "09:00-08:00=home_to_work",
        "06:30-08:30=sideways",
    ):
        with pytest.raises(ValueError):
            parse_windows(bad)


async def test_custom_windows_are_used() -> None:
    fetch = FakeFetch()
    windows = parse_windows("10:00-11:00=work_to_home")
    src = CommuteSource(
        "key",
        HOME,
        WORK,
        TZ,
        5,
        1440,
        FixedClock(local(2026, 11, 23, 10, 5)),
        fetch,
        windows=windows,
    )
    [record] = await src.fetch()
    assert record.payload["direction"] == "work_to_home"
    assert record.payload["in_window"] is True


async def test_morning_goes_home_to_work() -> None:
    fetch = FakeFetch()
    when = local(2026, 11, 23, 7, 0)
    [record] = await _source(when, fetch).fetch()
    assert fetch.calls == [("key", HOME, WORK)]
    assert (record.source, record.kind) == ("commute", "drive_time")
    assert record.external_id == when.isoformat()
    assert record.observed_at == when
    assert record.payload == {
        "direction": "home_to_work",
        "travel_seconds": 1260,
        "no_traffic_seconds": 1080,
        "delay_seconds": 180,
        "in_window": True,
    }


async def test_afternoon_goes_work_to_home() -> None:
    fetch = FakeFetch()
    [record] = await _source(local(2026, 11, 23, 16, 0), fetch).fetch()
    assert fetch.calls == [("key", WORK, HOME)]
    assert record.payload["direction"] == "work_to_home"


async def test_fetch_error_propagates_without_coordinates() -> None:
    fetch = FakeFetch(CommuteFetchError("tomtom request failed: HTTP 500"))
    with pytest.raises(CommuteFetchError) as exc:
        await _source(local(2026, 11, 23, 7, 0), fetch).fetch()
    assert HOME not in str(exc.value)


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        **extra,
    )


def _names(settings: Settings) -> list[str]:
    return [s.name for s in default_registry(settings).all()]


def test_registry_registers_with_key_and_both_coordinates() -> None:
    settings = _settings(tomtom_api_key="k", commute_home=HOME, commute_work=WORK)
    assert "commute" in _names(settings)


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {"tomtom_api_key": "k", "commute_home": HOME},
        {"tomtom_api_key": "k", "commute_work": WORK},
        {"commute_home": HOME, "commute_work": WORK},
        {"tomtom_api_key": "k", "commute_home": " ", "commute_work": WORK},
    ],
)
def test_registry_skips_commute_when_incomplete(extra: dict[str, object]) -> None:
    assert "commute" not in _names(_settings(**extra))


def test_defaults_and_blank_is_unset() -> None:
    s = _settings(tomtom_api_key="", commute_home="", commute_work="")
    assert (s.tomtom_api_key, s.commute_home, s.commute_work) == (None, None, None)
    assert (s.commute_interval_minutes, s.commute_max_age_minutes) == (5, 1440)
    assert s.commute_idle_interval_minutes == 10
    assert s.commute_windows == DEFAULT_WINDOWS_SPEC


@pytest.mark.parametrize("bad", ["abc", "57.0", "91,10", "57,181", "57,10,3", "nan,10"])
def test_bad_coordinates_rejected(bad: str) -> None:
    with pytest.raises(ValidationError) as exc:
        _settings(commute_home=bad)
    assert bad not in str(exc.value)


def test_coordinates_normalised() -> None:
    assert _settings(commute_home=" 57.0488 , 9.9217 ").commute_home == "57.0488,9.9217"


def test_bad_windows_rejected() -> None:
    with pytest.raises(ValidationError):
        _settings(commute_windows="nonsense")
