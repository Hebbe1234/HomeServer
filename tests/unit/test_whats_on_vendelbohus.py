from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from homeserver.sources.whats_on.skraaen import AdapterError
from homeserver.sources.whats_on.vendelbohus import PAGE_URL, VendelbohusAdapter, parse_page

TZ = ZoneInfo("Europe/Copenhagen")
FIXTURE = Path(__file__).parent.parent / "fixtures" / "whats_on" / "vendelbohus_det_sker.html"


def _html() -> str:
    return FIXTURE.read_text("utf-8")


def test_parse_maps_events() -> None:
    first, second, third = parse_page(_html(), TZ)
    assert first.title == "Testkoncert - Nordlys" and first.kind == "concert"
    assert first.venue == "Vendelbohus" and first.provider == "vendelbohus"
    assert first.start.isoformat() == "2030-12-16T20:00:00+01:00"
    assert first.url == "https://vendelbohus.dk/det-sker/events/testkoncert/"
    assert first.own_link is True
    # date at midnight: the time of day comes from eventTime
    assert second.start.isoformat() == "2031-01-09T15:00:00+01:00"
    assert second.kind == "theatre"
    assert second.venue == "Vendelbohus: Hjørring Teater"
    # no time at all: midnight; comedy has no own kind
    assert third.start.isoformat() == "2031-02-10T00:00:00+01:00"
    assert third.kind == "other"


def test_layout_change_raises_clear_error() -> None:
    with pytest.raises(AdapterError, match="vendelbohus"):
        parse_page("<html>nothing</html>", TZ)


def test_unreadable_event_raises() -> None:
    with pytest.raises(AdapterError, match="vendelbohus"):
        parse_page(_html().replace("2030-12-16T20:00:00", "soon"), TZ)


@pytest.mark.asyncio
@respx.mock
async def test_adapter_fetches_and_maps_errors() -> None:
    route = respx.get(PAGE_URL)
    route.mock(return_value=httpx.Response(200, text=_html()))
    async with httpx.AsyncClient() as client:
        assert len(await VendelbohusAdapter(TZ).fetch(client)) == 3
        route.mock(return_value=httpx.Response(403))
        with pytest.raises(AdapterError, match="HTTP 403"):
            await VendelbohusAdapter(TZ).fetch(client)
        route.mock(side_effect=httpx.ConnectError("secret-host"))
        with pytest.raises(AdapterError) as exc:
            await VendelbohusAdapter(TZ).fetch(client)
        assert "secret" not in str(exc.value)
