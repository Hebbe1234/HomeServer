from datetime import UTC, datetime, timedelta

import pytest

from homeserver.slow_drives import (
    SlowEvent,
    WeatherHour,
    candidate_causes,
    detect_slow_drive,
)

T = datetime(2026, 12, 3, 17, 10, tzinfo=UTC)


def ev(start: datetime, venue: str = "Gigantium", end: datetime | None = None) -> SlowEvent:
    return SlowEvent("Ice hockey", venue, start, end)


@pytest.mark.parametrize(
    ("latest", "typical", "verdict", "expected"),
    [
        (2280, 1440, "slower", 14.0),
        (2280, 1440, "much_slower", 14.0),
        (2280, 1440, "learning", None),
        (1440, 1440, "normal", None),
        (1000, 1440, "lighter", None),
        (2280, None, "slower", None),
    ],
)
def test_detect(latest: float, typical: float | None, verdict: str, expected: float | None) -> None:
    assert detect_slow_drive(latest, typical, verdict) == expected


@pytest.mark.parametrize(
    ("start_in_min", "expected"),
    [(14, False), (15, True), (45, True), (90, True), (91, False)],
)
def test_event_start_window_edges(start_in_min: int, expected: bool) -> None:
    # event with a very short explicit end so only the start window can match
    start = T + timedelta(minutes=start_in_min)
    cause = candidate_causes(T, [ev(start, end=start + timedelta(minutes=1))], None, [], 9.0)
    assert (cause is not None) is expected


@pytest.mark.parametrize(
    ("ended_min_ago", "expected"), [(0, True), (45, True), (46, False), (-1, False)]
)
def test_event_end_window_edges(ended_min_ago: int, expected: bool) -> None:
    end = T - timedelta(minutes=ended_min_ago)
    cause = candidate_causes(T, [ev(end - timedelta(hours=2), end=end)], None, [], 9.0)
    assert (cause is not None) is expected


def test_event_without_end_uses_default_duration() -> None:
    start = T - timedelta(hours=2, minutes=30) - timedelta(minutes=20)
    cause = candidate_causes(T, [ev(start)], None, [], 9.0)
    assert cause is not None and cause.kind == "event"


def test_event_cause_has_venue_and_label() -> None:
    cause = candidate_causes(T, [ev(T + timedelta(minutes=45))], None, [], 9.0)
    assert cause is not None
    assert (cause.kind, cause.venue, cause.minutes_lost) == ("event", "Gigantium", 9.0)
    assert cause.label == "Ice hockey at Gigantium 17:55"


def test_other_venue_ignored() -> None:
    assert candidate_causes(T, [ev(T + timedelta(minutes=45), "Biffen")], None, [], 9.0) is None


@pytest.mark.parametrize(
    ("weather", "label"),
    [
        (WeatherHour(precip_mm=1.0, temperature_c=6), "rain"),
        (WeatherHour(precip_mm=0.9, temperature_c=6), None),
        (WeatherHour(precip_mm=0.0, temperature_c=-3), None),
        (WeatherHour(precip_mm=0.2, temperature_c=0.0), "snow or ice"),
        (WeatherHour(precip_mm=0.2, temperature_c=0.1), None),
        (WeatherHour(precip_mm=0.0, temperature_c=1, weather_code=73), "snow"),
        (WeatherHour(precip_mm=None), None),
    ],
)
def test_weather(weather: WeatherHour, label: str | None) -> None:
    cause = candidate_causes(T, [], weather, [], 7.0)
    assert (cause.label if cause else None) == label
    assert cause is None or (cause.kind, cause.venue) == ("weather", None)


def test_day_kind_and_none() -> None:
    cause = candidate_causes(T, [], None, ["school break"], 5.0)
    assert cause is not None and (cause.kind, cause.label) == ("day_kind", "school break")
    assert candidate_causes(T, [], None, [], 5.0) is None


def test_priority_event_then_weather_then_day_kind() -> None:
    rain = WeatherHour(precip_mm=3.0)
    events = [ev(T + timedelta(minutes=30))]
    both = candidate_causes(T, events, rain, ["holiday"], 9.0)
    assert both is not None and both.kind == "event"
    wx = candidate_causes(T, [], rain, ["holiday"], 9.0)
    assert wx is not None and wx.kind == "weather"


def test_venue_aliases_and_hall_suffix() -> None:
    kongres = ev(T + timedelta(minutes=30), "Aalborg Kongres & Kultur Center: Store Sal")
    cause = candidate_causes(T, [kongres], None, [], 9.0)
    assert cause is not None and cause.venue == "AKKC"
    nk = candidate_causes(T, [ev(T + timedelta(minutes=30), "Nordkraft: Foo")], None, [], 9.0)
    assert nk is not None and nk.venue == "Nordkraft"
