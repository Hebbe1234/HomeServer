from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from homeserver.daylight import sunset_after_again
from homeserver.sources.weather.client import DailyLight

CPH = ZoneInfo("Europe/Copenhagen")


def _day(day: date, sunset_utc: str) -> DailyLight:
    hh, mm = map(int, sunset_utc.split(":"))
    return DailyLight(
        day=day.isoformat(),
        sunrise=datetime(day.year, day.month, day.day, 7, 0, tzinfo=UTC),
        sunset=datetime(day.year, day.month, day.day, hh, mm, tzinfo=UTC),
        daylight_seconds=0.0,
    )


def test_returns_first_day_with_local_sunset_after_threshold() -> None:
    # Winter: Copenhagen is UTC+1, so a 14:59Z sunset is 15:59 local, 15:00Z is 16:00 (not after).
    days = [
        _day(date(2027, 1, 7), "14:55"),
        _day(date(2027, 1, 8), "15:00"),
        _day(date(2027, 1, 9), "15:01"),
        _day(date(2027, 1, 10), "15:05"),
    ]
    assert sunset_after_again(days, CPH, today=date(2027, 1, 7)) == date(2027, 1, 9)


def test_dst_offset_is_applied_per_day() -> None:
    # 26 Mar 2027 is still UTC+1 (DST starts 28 Mar); 29 Mar is UTC+2, so 14:30Z is 16:30 local.
    days = [_day(date(2027, 3, 27), "14:30"), _day(date(2027, 3, 29), "14:30")]
    assert sunset_after_again(days, CPH, today=date(2027, 3, 27)) == date(2027, 3, 29)


def test_ignores_past_days_and_returns_none_when_not_in_data() -> None:
    days = [_day(date(2026, 12, 1), "16:00"), _day(date(2026, 12, 2), "14:40")]
    assert sunset_after_again(days, CPH, today=date(2026, 12, 2)) is None


def test_today_counts_when_it_already_qualifies() -> None:
    days = [_day(date(2027, 2, 1), "15:30")]
    assert sunset_after_again(days, CPH, today=date(2027, 2, 1)) == date(2027, 2, 1)


def test_custom_threshold() -> None:
    days = [_day(date(2026, 12, 2), "14:40"), _day(date(2026, 12, 3), "14:50")]
    assert sunset_after_again(days, CPH, today=date(2026, 12, 2), after=time(15, 45)) == date(
        2026, 12, 3
    )
