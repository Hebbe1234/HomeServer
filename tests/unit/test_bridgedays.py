from datetime import date
from zoneinfo import ZoneInfo

from homeserver.bridgedays import (
    BridgeDay,
    CalendarSpan,
    bridge_text,
    busy_dates,
    day_line,
    find_bridge_days,
    review_line,
)
from homeserver.daykind import fallback_holidays

TZ = ZoneInfo("Europe/Copenhagen")
H2026 = {**fallback_holidays(2025), **fallback_holidays(2026), **fallback_holidays(2027)}
# 2026: Kristi Himmelfartsdag Thu 14 May -> Fri 15 May is the bridge day (4 days off).
H = H2026


def test_finds_the_friday_after_ascension_with_four_days_off() -> None:
    found = find_bridge_days(date(2026, 5, 1), date(2026, 6, 30), H, set(), date(2026, 5, 1))
    assert [b.day for b in found] == [date(2026, 5, 15)]
    b = found[0]
    assert (b.days_off, b.block_start, b.block_end) == (4, date(2026, 5, 14), date(2026, 5, 17))
    assert bridge_text(b) == "Fri 15 May is a bridge day: take it off and get 4 days"


def test_calendar_busy_day_is_not_listed() -> None:
    found = find_bridge_days(date(2026, 5, 1), date(2026, 6, 30), H, {date(2026, 5, 15)})
    assert found == []


def test_only_a_workday_next_to_a_holiday_and_a_weekend_counts() -> None:
    holidays = {date(2026, 9, 3): "Thu", date(2026, 9, 21): "Mon"}
    found = find_bridge_days(date(2026, 9, 1), date(2026, 9, 30), holidays, set())
    # Fri 4 Sep (Thu holiday, weekend) gives 4 days; Fri 18 Sep is just before a weekend.
    assert [(b.day, b.days_off) for b in found] == [(date(2026, 9, 4), 4)]


def test_longer_block_ranks_first() -> None:
    holidays = {date(2026, 9, 3): "Thu", date(2026, 10, 1): "Thu", date(2026, 10, 5): "Mon"}
    # Fri 4 Sep: 4 days. Fri 2 Oct: Thu holiday .. Mon 5 holiday = Thu-Mon, 5 days.
    found = find_bridge_days(date(2026, 9, 1), date(2026, 10, 31), holidays, set())
    assert [(b.day, b.days_off) for b in found] == [(date(2026, 10, 2), 5), (date(2026, 9, 4), 4)]


def test_unchecked_beyond_the_calendar_window() -> None:
    found = find_bridge_days(date(2026, 5, 1), date(2026, 5, 31), H, set(), date(2026, 5, 10))
    assert found[0].calendar_checked is False
    found = find_bridge_days(date(2026, 5, 1), date(2026, 5, 31), H, set(), date(2026, 5, 20))
    assert found[0].calendar_checked is True


def test_busy_dates_cover_all_day_and_timed_events() -> None:
    spans = [
        CalendarSpan("2026-05-14", "2026-05-16", True),  # 14th and 15th (end exclusive)
        CalendarSpan("2026-06-01T22:00:00+02:00", "2026-06-02T01:00:00+02:00", False),
        CalendarSpan("2026-06-10T09:00:00+02:00", "2026-06-11T00:00:00+02:00", False),
    ]
    assert busy_dates(spans, TZ) == {
        date(2026, 5, 14),
        date(2026, 5, 15),
        date(2026, 6, 1),
        date(2026, 6, 2),
        date(2026, 6, 10),
    }


def _b(day: date, n: int) -> BridgeDay:
    return BridgeDay(day, n, day, day, True)


def test_line_is_the_best_within_eight_weeks_and_hidden_otherwise() -> None:
    found = [_b(date(2026, 10, 2), 5), _b(date(2026, 5, 15), 4), _b(date(2026, 5, 22), 3)]
    assert day_line(found, date(2026, 5, 1)) == (
        "Fri 15 May is a bridge day: take it off and get 4 days"
    )
    assert day_line(found, date(2026, 6, 20)) is None
    assert day_line([], date(2026, 5, 1)) is None
    assert day_line([_b(date(2026, 5, 15), 4)], date(2026, 5, 16)) is None  # in the past


def test_review_line_top_three() -> None:
    found = [_b(date(2026, 5, 15), 4), _b(date(2026, 10, 2), 5)]
    assert (
        review_line(found) == "Bridge days ahead: Fri 15 May (4 days off), Fri 2 Oct (5 days off)"
    )
    assert review_line([]) is None
