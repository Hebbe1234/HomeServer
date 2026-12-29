from datetime import date

from homeserver.trips import DEFAULT_PACKING, days_until, status

TODAY = date(2027, 3, 10)


def test_days_until_counts_calendar_days() -> None:
    assert days_until(date(2027, 3, 10), TODAY) == 0
    assert days_until(date(2027, 3, 17), TODAY) == 7
    assert days_until(date(2027, 3, 1), TODAY) == -9


def test_status_upcoming_under_way_done() -> None:
    start, end = date(2027, 3, 12), date(2027, 3, 15)
    assert status(start, end, date(2027, 3, 11)) == "upcoming"
    assert status(start, end, start) == "under_way"
    assert status(start, end, date(2027, 3, 14)) == "under_way"
    assert status(start, end, end) == "under_way"
    assert status(start, end, date(2027, 3, 16)) == "done"


def test_one_day_trip_is_under_way_on_its_day() -> None:
    d = date(2027, 3, 12)
    assert status(d, d, d) == "under_way"


def test_default_packing_template_is_a_clean_dozen() -> None:
    assert 10 <= len(DEFAULT_PACKING) <= 14
    assert len(set(DEFAULT_PACKING)) == len(DEFAULT_PACKING)
    assert all(item.strip() == item and item for item in DEFAULT_PACKING)
