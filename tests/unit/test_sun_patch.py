from datetime import date

import pytest
from pydantic import ValidationError

from homeserver.core.config import Settings
from homeserver.sun_patch import (
    SunWindow,
    in_azimuth_range,
    parse_sun_windows,
    solar_position,
    sun_patches,
)

LAT, LON = 57.05, 9.92
TZ = "Europe/Copenhagen"


def test_solar_noon_elevation_in_december() -> None:
    # Declination on 4 Dec is about -22.2, so noon elevation is 90 - 57.05 - 22.2 = 10.75.
    day = date(2026, 12, 4)
    best = max(solar_position(day, h / 60, LAT, LON, TZ)[1] for h in range(10 * 60, 14 * 60))
    assert best == pytest.approx(10.75, abs=1.0)


def test_azimuth_is_south_at_noon_and_east_in_morning() -> None:
    day = date(2026, 6, 21)
    noon = max(range(10 * 60, 15 * 60), key=lambda m: solar_position(day, m / 60, LAT, LON, TZ)[1])
    az, _ = solar_position(day, noon / 60, LAT, LON, TZ)
    assert az == pytest.approx(180, abs=2)
    az_morning, el = solar_position(day, 8.0, LAT, LON, TZ)
    assert 80 < az_morning < 120
    assert el > 20


def test_known_summer_elevation() -> None:
    day = date(2026, 6, 21)
    best = max(solar_position(day, m / 60, LAT, LON, TZ)[1] for m in range(11 * 60, 15 * 60))
    assert best == pytest.approx(90 - 57.05 + 23.44, abs=1.0)


def test_parse_windows() -> None:
    assert parse_sun_windows("") == []
    assert parse_sun_windows("  ") == []
    assert parse_sun_windows("kitchen:200-250@6, balcony:230-290@4.5") == [
        SunWindow("kitchen", 200.0, 250.0, 6.0),
        SunWindow("balcony", 230.0, 290.0, 4.5),
    ]


@pytest.mark.parametrize(
    "value",
    [
        "kitchen",
        "kitchen:200-250",
        "kitchen:200-250@x",
        ":200-250@6",
        "k:200-200@6",
        "k:-10-20@6",
        "k:200-361@6",
        "k:200-250@95",
        "k:200-250@-1",
        "k:200-250@6,k:10-20@2",
        "k:200-250@6,",
    ],
)
def test_parse_rejects_malformed(value: str) -> None:
    with pytest.raises(ValueError):
        parse_sun_windows(value)


def test_azimuth_range_wraps_through_north() -> None:
    assert in_azimuth_range(355, 350, 20)
    assert in_azimuth_range(10, 350, 20)
    assert not in_azimuth_range(180, 350, 20)
    assert in_azimuth_range(220, 200, 250)
    assert not in_azimuth_range(260, 200, 250)


def test_settings_validate_sun_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOMESERVER_DATABASE_URL", "postgresql://u@h/db")
    monkeypatch.setenv("HOMESERVER_HOME_LAT", "57.05")
    monkeypatch.setenv("HOMESERVER_HOME_LON", "9.92")
    monkeypatch.setenv("HOMESERVER_SUN_WINDOWS", "")
    assert parse_sun_windows(Settings().sun_windows) == []  # type: ignore[call-arg]
    monkeypatch.setenv("HOMESERVER_SUN_WINDOWS", "kitchen:200-250@6")
    assert len(parse_sun_windows(Settings().sun_windows)) == 1  # type: ignore[call-arg]
    monkeypatch.setenv("HOMESERVER_SUN_WINDOWS", "kitchen:oops")
    with pytest.raises(ValidationError):
        Settings()  # type: ignore[call-arg]


SUMMER = date(2026, 6, 21)
ALL_SUN = dict.fromkeys(range(24), 500.0)


def test_patch_in_south_window_around_midday() -> None:
    win = SunWindow("south", 150, 210, 10)
    out = sun_patches(SUMMER, [win], ALL_SUN, LAT, LON, TZ)
    ((start, end),) = out["south"]
    assert 10 <= start.hour <= 12
    assert 13 <= end.hour <= 15
    assert start.tzinfo is not None


def test_irradiance_threshold_blocks_and_hours_merge() -> None:
    win = SunWindow("south", 150, 210, 10)
    irr = dict(ALL_SUN)
    for h in range(24):
        irr[h] = 100.0 if h == 12 else 500.0
    out = sun_patches(SUMMER, [win], irr, LAT, LON, TZ)
    assert all(not (s.hour == 12 or (s.hour < 12 < e.hour)) for s, e in out["south"])
    irr_exact = dict.fromkeys(range(24), 120.0)  # must be strictly above 120
    assert sun_patches(SUMMER, [win], irr_exact, LAT, LON, TZ)["south"] == []
    full = sun_patches(SUMMER, [win], ALL_SUN, LAT, LON, TZ)["south"]
    assert len(full) == 1  # adjacent hours merge into one range


def test_missing_hours_count_as_no_sun() -> None:
    win = SunWindow("south", 150, 210, 10)
    assert sun_patches(SUMMER, [win], {}, LAT, LON, TZ)["south"] == []


def test_clearing_height_blocks() -> None:
    win = SunWindow("south", 150, 210, 80)
    assert sun_patches(SUMMER, [win], ALL_SUN, LAT, LON, TZ)["south"] == []


def test_short_patches_dropped() -> None:
    # A narrow window the sun crosses in under 20 minutes.
    win = SunWindow("slit", 180, 183, 0)
    assert sun_patches(SUMMER, [win], ALL_SUN, LAT, LON, TZ)["slit"] == []


def test_north_wrapping_window_in_summer() -> None:
    # June sun rises in the north-east (~35 deg) and sets in the north-west, below horizon at north.
    win = SunWindow("north", 350, 20, 0)
    out = sun_patches(SUMMER, [win], ALL_SUN, LAT, LON, TZ)
    assert out["north"] == []
    wide = SunWindow("ne", 330, 60, 0)
    (start, _), *_ = sun_patches(SUMMER, [wide], ALL_SUN, LAT, LON, TZ)["ne"]
    assert start.hour < 5


def test_december_low_sun_cleared_by_low_height() -> None:
    day = date(2026, 12, 4)
    low = sun_patches(day, [SunWindow("s", 150, 210, 3)], ALL_SUN, LAT, LON, TZ)["s"]
    high = sun_patches(day, [SunWindow("s", 150, 210, 9)], ALL_SUN, LAT, LON, TZ)["s"]
    assert low and sum((e - s).total_seconds() for s, e in low) > sum(
        (e - s).total_seconds() for s, e in high
    )
