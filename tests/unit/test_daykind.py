import json
from datetime import date
from pathlib import Path

import httpx
import pytest
import respx

from homeserver.daykind import (
    DayKind,
    HolidayFetchError,
    day_kind,
    easter_sunday,
    fallback_holidays,
    fetch_holidays,
    parse_nager,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "daykind"
URL = "https://date.nager.at/api/v3/PublicHolidays/2027/DK"


def _fixture(year: int) -> list[dict[str, object]]:
    data = json.loads((FIXTURES / f"nager_dk_{year}.json").read_text(encoding="utf-8"))
    assert isinstance(data, list)
    return data


def test_easter_sunday_known_dates() -> None:
    assert easter_sunday(2026) == date(2026, 4, 5)
    assert easter_sunday(2027) == date(2027, 3, 28)
    assert easter_sunday(2028) == date(2028, 4, 16)


def test_parse_nager_keeps_public_holidays_with_local_names() -> None:
    holidays = parse_nager(_fixture(2027))
    assert holidays[date(2027, 3, 25)] == "Skærtorsdag"
    assert holidays[date(2027, 3, 26)] == "Langfredag"
    assert holidays[date(2027, 5, 6)] == "Kristi Himmelfartsdag"
    # Optional bank/school days are not public holidays.
    assert date(2027, 5, 7) not in holidays
    assert date(2027, 12, 24) not in holidays
    assert len(holidays) == 10


@pytest.mark.parametrize("year", [2026, 2027, 2028])
def test_fallback_matches_nager_dates(year: int) -> None:
    assert set(fallback_holidays(year)) == set(parse_nager(_fixture(year)))


def test_fallback_has_local_names() -> None:
    assert fallback_holidays(2027)[date(2027, 5, 6)] == "Kristi Himmelfartsdag"


async def test_fetch_holidays_parses_response() -> None:
    with respx.mock:
        respx.get(URL).mock(return_value=httpx.Response(200, json=_fixture(2027)))
        async with httpx.AsyncClient() as client:
            holidays = await fetch_holidays(client, 2027)
    assert holidays[date(2027, 12, 25)] == "Juledag / 1. juledag"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"error": "x"}),
        httpx.Response(200, json=[]),
    ],
)
async def test_fetch_holidays_failures_raise(response: httpx.Response) -> None:
    with respx.mock:
        respx.get(URL).mock(return_value=response)
        async with httpx.AsyncClient() as client:
            with pytest.raises(HolidayFetchError):
                await fetch_holidays(client, 2027)


async def test_fetch_holidays_network_error_raises() -> None:
    with respx.mock:
        respx.get(URL).mock(side_effect=httpx.ConnectError("down"))
        async with httpx.AsyncClient() as client:
            with pytest.raises(HolidayFetchError):
                await fetch_holidays(client, 2027)


def test_day_kind_basic() -> None:
    holidays = fallback_holidays(2027)
    assert day_kind(date(2027, 5, 5), holidays) == DayKind.WORKDAY  # Wednesday
    assert day_kind(date(2027, 5, 8), holidays) == DayKind.WEEKEND  # Saturday
    assert day_kind(date(2027, 5, 6), holidays) == DayKind.HOLIDAY  # Ascension Thursday


def test_holiday_on_a_weekend_is_a_holiday() -> None:
    assert day_kind(date(2027, 3, 28), fallback_holidays(2027)) == DayKind.HOLIDAY  # Easter Sunday


def test_friday_after_ascension_is_a_bridge_day() -> None:
    assert day_kind(date(2027, 5, 7), fallback_holidays(2027)) == DayKind.BRIDGE
    assert day_kind(date(2026, 5, 15), fallback_holidays(2026)) == DayKind.BRIDGE


def test_monday_before_a_tuesday_holiday_is_a_bridge_day() -> None:
    holidays = {date(2027, 6, 8): "Test"}  # Tuesday
    assert day_kind(date(2027, 6, 7), holidays) == DayKind.BRIDGE


def test_workday_between_ordinary_days_is_not_a_bridge() -> None:
    assert day_kind(date(2027, 5, 4), fallback_holidays(2027)) == DayKind.WORKDAY


def test_bridge_across_year_boundary_needs_neighbour_holidays() -> None:
    holidays = {**fallback_holidays(2026), **fallback_holidays(2027)}
    # Fri 1 Jan 2027 is a holiday; Thu 31 Dec 2026 sits before it, Fri 25 Dec 2026 is a holiday.
    assert day_kind(date(2026, 12, 31), holidays) == DayKind.WORKDAY
    # Fri 2 Jan 2026: Thu 1 Jan holiday before, Saturday after.
    assert day_kind(date(2026, 1, 2), fallback_holidays(2026)) == DayKind.BRIDGE
