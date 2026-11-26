import json
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from homeserver.sources.whats_on.jyske_opera import FEED_URL, JyskeOperaAdapter, parse_feed
from homeserver.sources.whats_on.skraaen import AdapterError

TZ = ZoneInfo("Europe/Copenhagen")
FIXTURE = Path(__file__).parent.parent / "fixtures" / "whats_on" / "jyske_opera_getdates.json"


def _body() -> list:
    return json.loads(FIXTURE.read_text("utf-8"))


def test_parse_maps_rows_and_skips_bad_ones() -> None:
    events = parse_feed(_body(), TZ)
    assert len(events) == 3
    first, second, third = events
    assert first.kind == "theatre" and first.provider == "jyske_opera"
    assert first.title == "Testoperaen" and first.venue == "Testhuset Aarhus"
    assert first.start.isoformat() == "2030-01-12T19:30:00+01:00"
    assert first.url == "https://billet.example.invalid/tickets/1/"
    assert second.url == "https://jyske-opera.dk/forestillinger/testoperaen/"
    assert third.title == "Opgavernes Bogklub laeser Testoperaen"


@pytest.mark.parametrize("body", [{}, [], [{}], [{"dates": "x"}], [{"dates": []}]])
def test_layout_change_raises_clear_error(body: object) -> None:
    with pytest.raises(AdapterError, match="jyske_opera"):
        parse_feed(body, TZ)


def test_all_rows_unparseable_raises() -> None:
    with pytest.raises(AdapterError, match="jyske_opera"):
        parse_feed([{"dates": [{"title": "x", "datetime": "nope"}]}], TZ)


@pytest.mark.asyncio
@respx.mock
async def test_adapter_fetches_and_maps_errors() -> None:
    route = respx.get(FEED_URL)
    route.mock(return_value=httpx.Response(200, json=_body()))
    async with httpx.AsyncClient() as client:
        assert len(await JyskeOperaAdapter(TZ).fetch(client)) == 3
        route.mock(return_value=httpx.Response(503))
        with pytest.raises(AdapterError, match="HTTP 503"):
            await JyskeOperaAdapter(TZ).fetch(client)
        route.mock(return_value=httpx.Response(200, text="<html>"))
        with pytest.raises(AdapterError, match="non-JSON"):
            await JyskeOperaAdapter(TZ).fetch(client)
