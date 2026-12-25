from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from homeserver.sources.whats_on.nordkraft import CALENDAR_URL, NordkraftAdapter, parse_calendar
from homeserver.sources.whats_on.skraaen import AdapterError

TZ = ZoneInfo("Europe/Copenhagen")
FIXTURE = Path(__file__).parent.parent / "fixtures" / "whats_on" / "nordkraft_kalender.html"
TODAY = date(2030, 12, 28)


def _html() -> str:
    return FIXTURE.read_text("utf-8")


def test_parse_maps_events_and_skips_own_adapter_venues() -> None:
    events = parse_calendar(_html(), TZ, TODAY)
    assert [e.title for e in events] == ["Testdukken & Co", "Rytmeaften", "Motionsdag"]
    first, second, third = events
    assert first.kind == "theatre" and first.venue == "Nordkraft: Teater Nordkraft"
    assert first.provider == "nordkraft"
    assert first.start.isoformat() == "2030-12-30T10:00:00+01:00"
    assert first.end is not None and first.end.isoformat() == "2030-12-30T10:35:00+01:00"
    assert first.url == "https://example.invalid/program/testdukken/"
    # year rolls over after new year; no link falls back to the calendar page
    assert second.start.isoformat() == "2031-01-02T20:00:00+01:00"
    assert second.kind == "concert" and second.end is None
    assert second.url == "https://nordkraft.dk/kalender.aspx"
    assert third.kind == "sport"


def test_layout_change_raises_clear_error() -> None:
    with pytest.raises(AdapterError, match="nordkraft"):
        parse_calendar("<html>no events</html>", TZ, TODAY)


def test_unreadable_row_raises() -> None:
    bad = _html().replace("30.12", "xx.yy")
    with pytest.raises(AdapterError, match="nordkraft"):
        parse_calendar(bad, TZ, TODAY)


@pytest.mark.asyncio
@respx.mock
async def test_adapter_fetches_and_maps_errors() -> None:
    route = respx.get(url__startswith=CALENDAR_URL)
    route.mock(return_value=httpx.Response(200, text=_html()))
    async with httpx.AsyncClient() as client:
        assert len(await NordkraftAdapter(TZ).fetch(client)) == 3
        assert "start=" in str(route.calls.last.request.url)
        route.mock(return_value=httpx.Response(503))
        with pytest.raises(AdapterError, match="HTTP 503"):
            await NordkraftAdapter(TZ).fetch(client)
        route.mock(side_effect=httpx.ConnectError("secret-host"))
        with pytest.raises(AdapterError) as exc:
            await NordkraftAdapter(TZ).fetch(client)
        assert "secret" not in str(exc.value)


def test_colon_time_separator_is_accepted() -> None:
    # Seen live 2026-12-25: one row said "16:00", the rest "16.00"; it failed the whole fetch.
    row = (
        '<div class="enEvent item_1"><span class="enEventDato">29.12</span>'
        '<span class="enEventTid">16:00 til 17:30</span>'
        '<span class="thumbBillede">Kolon</span>'
        '<span class="enEventAuthor">Teater Nordkraft</span></div>'
    )
    (event,) = parse_calendar(row, TZ, TODAY)
    assert event.start.isoformat() == "2030-12-29T16:00:00+01:00"
    assert event.end is not None and event.end.isoformat() == "2030-12-29T17:30:00+01:00"
