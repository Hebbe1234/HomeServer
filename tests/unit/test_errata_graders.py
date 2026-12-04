from datetime import date
from typing import Any

import pytest

from homeserver.errata_grading import (
    Claim,
    Outcome,
    grade_cloud_cover,
    grade_commute,
    grade_price_hourly,
)

DAY = date(2026, 12, 1)


def _c(kind: str, **value: Any) -> Claim:
    return Claim(kind, DAY, value)


@pytest.mark.parametrize(
    ("claimed", "seconds", "expected"),
    [
        (25, [1500.0, 1560.0, 1440.0], "hit"),
        (25, [1500.0, 2400.0, 2300.0], "miss"),  # median 2300 s = 38 min
        (25, [], "ungradable"),
    ],
)
def test_commute(claimed: int, seconds: list[float], expected: Outcome) -> None:
    grade = grade_commute(_c("commute_verdict", minutes=claimed), {"travel_seconds": seconds})
    assert grade.outcome == expected


def test_commute_tolerance_scales_for_long_drives() -> None:
    claim = _c("commute_verdict", minutes=60)  # 20 % = 12 min
    assert grade_commute(claim, {"travel_seconds": [71 * 60.0]}).outcome == "hit"
    assert grade_commute(claim, {"travel_seconds": [73 * 60.0]}).outcome == "miss"


@pytest.mark.parametrize(
    ("claimed", "observed", "expected"),
    [
        (10, {"cloud_pct": [20.0, 30.0]}, "hit"),
        (10, {"cloud_pct": [90.0, 100.0]}, "miss"),
        (10, {"cloud_pct": []}, "ungradable"),
        (10, {}, "ungradable"),
        (None, {"cloud_pct": [10.0]}, "ungradable"),
    ],
)
def test_cloud_cover(claimed: Any, observed: dict[str, Any], expected: Outcome) -> None:
    assert grade_cloud_cover(_c("sky_tonight", cloud_pct=claimed), observed).outcome == expected


@pytest.mark.parametrize(
    ("observed", "expected"),
    [
        (
            {"window_hours": 3, "window_prices": [0.5] * 3, "day_prices": [0.5] * 3 + [2.0] * 21},
            "hit",
        ),
        (
            {"window_hours": 3, "window_prices": [3.0] * 3, "day_prices": [3.0] * 3 + [1.0] * 21},
            "miss",
        ),
        ({"window_hours": 3, "window_prices": [0.5] * 2, "day_prices": [1.0] * 24}, "ungradable"),
        ({"window_hours": 3, "window_prices": [0.5] * 3, "day_prices": []}, "ungradable"),
        ({}, "ungradable"),
    ],
)
def test_price_hourly(observed: dict[str, Any], expected: Outcome) -> None:
    assert grade_price_hourly(_c("cheapest_hours"), observed).outcome == expected
