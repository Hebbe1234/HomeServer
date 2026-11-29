from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.fresh_air import ForecastHour, suggest_slot
from homeserver.queries import EventResult

TZ = ZoneInfo("Europe/Copenhagen")


def local(day: int, hour: int) -> datetime:
    """November 2026 local Copenhagen time (UTC+1) as UTC."""
    return datetime(2026, 11, day, hour, tzinfo=TZ).astimezone(UTC)


NOW = local(25, 10)  # Wednesday 10:00


def hours(
    first: datetime,
    count: int,
    temp: float = 6.0,
    rain: float = 0.0,
    wind: float = 12.0,
) -> list[ForecastHour]:
    return [ForecastHour(first + timedelta(hours=i), temp, rain, wind) for i in range(count)]


def event(start: datetime, end: datetime, all_day: bool = False) -> EventResult:
    return EventResult(
        "e", "x", start.astimezone(TZ).isoformat(), end.astimezone(TZ).isoformat(), all_day
    )


def test_below_threshold_or_unknown_gives_nothing() -> None:
    forecast = hours(local(25, 11), 40)
    assert suggest_slot(1, forecast, [], NOW, TZ) is None
    assert suggest_slot(0, forecast, [], NOW, TZ) is None
    assert suggest_slot(None, forecast, [], NOW, TZ) is None


def test_streak_two_with_a_dry_free_slot_gives_one_line() -> None:
    forecast = hours(local(25, 11), 10, rain=1.0) + hours(local(25, 21), 20)
    s = suggest_slot(3, forecast, [], NOW, TZ)
    assert s is not None
    assert (
        s.text == "3 days indoors; Tomorrow 09:00-12:00 is dry and mild, and your calendar is free"
    )
    assert (s.slot.starts_at, s.slot.ends_at) == (local(26, 9), local(26, 12))


def test_weekday_name_beyond_tomorrow_and_today_word() -> None:
    today = suggest_slot(2, hours(local(25, 11), 6), [], NOW, TZ)
    assert today is not None and today.text.startswith("2 days indoors; Today 11:00-14:00")
    later = suggest_slot(2, hours(local(27, 9), 3), [], local(25, 12), TZ)
    assert later is not None and "Friday 09:00-12:00" in later.text


def test_no_slot_when_wet_cold_windy_dark_or_too_short() -> None:
    now = local(25, 17)
    assert suggest_slot(3, hours(local(25, 17), 40, rain=0.5), [], now, TZ) is None
    assert suggest_slot(3, hours(local(25, 17), 40, temp=1.0), [], now, TZ) is None
    assert suggest_slot(3, hours(local(25, 17), 40, wind=45.0), [], now, TZ) is None
    assert suggest_slot(3, hours(local(25, 16), 17), [], now, TZ) is None  # only dark hours
    one_hour = hours(local(26, 9), 1) + hours(local(26, 10), 1, rain=2.0)
    assert suggest_slot(3, one_hour, [], now, TZ) is None


def test_busy_calendar_blocks_the_slot_and_all_day_events_do_not() -> None:
    forecast = hours(local(25, 11), 5) + hours(local(26, 9), 3, rain=2.0)
    timed = event(local(25, 12), local(25, 13))
    s = suggest_slot(3, forecast, [timed], NOW, TZ)
    assert s is not None and "Today 13:00-16:00" in s.text
    midday = event(local(25, 11), local(25, 16))
    assert suggest_slot(3, forecast, [midday], NOW, TZ) is None
    all_day = EventResult("a", "Holiday", "2026-11-25", "2026-11-26", True)
    s = suggest_slot(3, forecast, [all_day], NOW, TZ)
    assert s is not None and "Today 11:00-14:00" in s.text


def test_only_the_next_48_hours_count() -> None:
    assert suggest_slot(3, hours(local(27, 9), 3), [], NOW, TZ) is None
