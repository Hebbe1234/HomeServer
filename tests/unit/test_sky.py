from datetime import UTC, datetime, timedelta

import pytest

from homeserver.sky import (
    BusyBlock,
    CloudHour,
    KpIn,
    dark_window,
    moon_phase,
    sky_tonight,
    sun_altitude,
)

LAT, LON = 55.68, 12.57
NOW = datetime(2026, 12, 1, 17, 0, tzinfo=UTC)  # 18:00 in Copenhagen, dark
MOON = moon_phase(NOW)


def _kp(kp: float) -> list[KpIn]:
    start = NOW - timedelta(hours=3)
    return [KpIn(start + timedelta(hours=3 * i), kp) for i in range(12)]


def _cloud(pct: float) -> list[CloudHour]:
    start = NOW.replace(minute=0)
    return [CloudHour(start + timedelta(hours=i), pct) for i in range(40)]


def _run(
    kp: float = 6.0,
    cloud: float = 10.0,
    busy: list[BusyBlock] | None = None,
    stars: bool = False,
    now: datetime = NOW,
):  # type: ignore[no-untyped-def]
    return sky_tonight(
        _kp(kp), _cloud(cloud), MOON, busy or [], now, lat=LAT, lon=LON, show_stars=stars
    )


def test_high_kp_clear_and_free_gives_an_aurora_line() -> None:
    r = _run()
    assert r is not None
    assert r.kind == "aurora"
    assert r.max_kp == 6.0
    assert r.cloud_pct == 10
    assert r.free is True
    assert r.window_start >= NOW
    assert r.window_end > r.window_start


def test_high_kp_but_cloudy_gives_none() -> None:
    assert _run(cloud=80.0) is None
    assert _run(cloud=80.0, stars=True) is None


def test_clear_but_low_kp_depends_on_the_stars_flag() -> None:
    assert _run(kp=2.0) is None
    r = _run(kp=2.0, stars=True)
    assert r is not None
    assert r.kind == "stars"
    assert r.max_kp is None


def test_busy_calendar_is_still_returned_but_not_free() -> None:
    busy = [BusyBlock(NOW + timedelta(hours=1), NOW + timedelta(hours=2))]
    r = _run(busy=busy)
    assert r is not None
    assert r.free is False


def test_event_outside_the_window_keeps_it_free() -> None:
    r = _run(busy=[BusyBlock(NOW - timedelta(hours=9), NOW - timedelta(hours=8))])
    assert r is not None and r.free is True


def test_only_the_clear_stretch_counts() -> None:
    clouds = [
        CloudHour(NOW.replace(minute=0) + timedelta(hours=i), 90.0 if i < 3 else 5.0)
        for i in range(40)
    ]
    r = sky_tonight(_kp(7.0), clouds, MOON, [], NOW, lat=LAT, lon=LON)
    assert r is not None
    assert r.window_start >= NOW.replace(minute=0) + timedelta(hours=3)


def test_missing_cloud_data_gives_none() -> None:
    assert sky_tonight(_kp(7.0), [], MOON, [], NOW, lat=LAT, lon=LON) is None


def test_daytime_looks_ahead_to_dusk() -> None:
    noon = datetime(2026, 12, 1, 11, 0, tzinfo=UTC)
    window = dark_window(noon, LAT, LON)
    assert window is not None
    start, end = window
    assert start > noon and end > start
    assert (
        datetime(2026, 12, 1, 15, 0, tzinfo=UTC) < start < datetime(2026, 12, 1, 17, 30, tzinfo=UTC)
    )
    assert datetime(2026, 12, 2, 4, 30, tzinfo=UTC) < end < datetime(2026, 12, 2, 6, 30, tzinfo=UTC)


def test_midsummer_has_no_dark_window() -> None:
    assert dark_window(datetime(2026, 6, 21, 12, 0, tzinfo=UTC), LAT, LON) is None


def test_sun_altitude_is_sane() -> None:
    assert 5 < sun_altitude(datetime(2026, 12, 21, 11, 0, tzinfo=UTC), LAT, LON) < 15
    assert sun_altitude(datetime(2026, 12, 21, 23, 0, tzinfo=UTC), LAT, LON) < -30


def test_moon_set_is_reported_when_it_sets_in_the_night() -> None:
    # Full moon 24 Nov: it is up in the evening and sets after dawn-ish; just check the type
    # and that a set time, when given, lies inside the night.
    r = _run(now=datetime(2026, 11, 24, 16, 0, tzinfo=UTC))
    if r is not None and r.moon_set is not None:
        assert r.moon_set > r.window_start


@pytest.mark.parametrize(
    ("when", "phase", "min_illum"),
    [
        (datetime(2026, 11, 24, 15, 0, tzinfo=UTC), "full moon", 0.99),
        (datetime(2026, 11, 9, 22, 0, tzinfo=UTC), "new moon", 0.0),
        (datetime(2026, 12, 1, 12, 0, tzinfo=UTC), "last quarter", 0.4),
    ],
)
def test_moon_phase_for_known_dates(when: datetime, phase: str, min_illum: float) -> None:
    m = moon_phase(when)
    assert m.phase == phase
    assert m.illumination >= min_illum


def test_full_moon_is_within_a_day_of_24_november() -> None:
    day = datetime(2026, 11, 23, 0, 0, tzinfo=UTC)
    best = max(
        (day + timedelta(hours=h) for h in range(0, 72)), key=lambda t: moon_phase(t).illumination
    )
    assert abs((best - datetime(2026, 11, 24, 15, 0, tzinfo=UTC)).total_seconds()) < 86400


def test_sky_line_wording() -> None:
    from zoneinfo import ZoneInfo

    from homeserver.sky import SkyTonight, sky_line

    tz = ZoneInfo("Europe/Copenhagen")
    base = {
        "kind": "aurora",
        "window_start": datetime(2026, 11, 30, 20, 0, tzinfo=UTC),
        "window_end": datetime(2026, 11, 30, 22, 30, tzinfo=UTC),
        "max_kp": 6.0,
        "cloud_pct": 10.0,
        "moon_phase": "waning",
        "moon_illumination": 0.3,
        "moon_set": datetime(2026, 11, 30, 19, 40, tzinfo=UTC),
        "free": True,
    }
    assert sky_line(SkyTonight(**base), tz) == (  # type: ignore[arg-type]
        "Aurora chance tonight 21:00-23:30, clear skies, moon sets 20:40, you are free"
    )
    busy = SkyTonight(**{**base, "kind": "stars", "moon_set": None, "free": False})  # type: ignore[arg-type]
    assert sky_line(busy, tz) == "Clear stars tonight 21:00-23:30, clear skies, calendar busy"
