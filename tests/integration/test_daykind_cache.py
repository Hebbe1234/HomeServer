import json
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import respx
from sqlalchemy.orm import Session

from homeserver.daykind import fallback_holidays, holidays_for_years
from homeserver.store.models import HolidayYearRow

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "daykind" / "nager_dk_2027.json"
URL = "https://date.nager.at/api/v3/PublicHolidays/2027/DK"
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def _body() -> list[dict[str, object]]:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    return data


async def test_fetched_year_is_cached_and_not_refetched(session: Session) -> None:
    with respx.mock:
        route = respx.get(URL).mock(return_value=httpx.Response(200, json=_body()))
        async with httpx.AsyncClient() as client:
            first = await holidays_for_years(session, client, [2027], NOW)
            second = await holidays_for_years(session, client, [2027], NOW)
    assert route.call_count == 1
    assert first == second
    assert first[date(2027, 5, 6)] == "Kristi Himmelfartsdag"
    row = session.get(HolidayYearRow, ("DK", 2027))
    assert row is not None and row.source == "nager"


async def test_api_down_uses_fallback_and_is_retried_next_time(session: Session) -> None:
    with respx.mock:
        respx.get(URL).mock(return_value=httpx.Response(503))
        async with httpx.AsyncClient() as client:
            holidays = await holidays_for_years(session, client, [2027], NOW)
    assert holidays == fallback_holidays(2027)
    assert session.get(HolidayYearRow, ("DK", 2027)) is None

    with respx.mock:
        route = respx.get(URL).mock(return_value=httpx.Response(200, json=_body()))
        async with httpx.AsyncClient() as client:
            await holidays_for_years(session, client, [2027], NOW)
    assert route.call_count == 1
    assert session.get(HolidayYearRow, ("DK", 2027)) is not None
