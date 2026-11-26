import json
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from homeserver.sources.whats_on.musikkens_hus import FEED_URL, MusikkensHusAdapter, parse_feed
from homeserver.sources.whats_on.skraaen import AdapterError

TZ = ZoneInfo("Europe/Copenhagen")
FIXTURE = Path(__file__).parent.parent / "fixtures" / "whats_on" / "musikkens_hus_events.json"


def _body() -> dict:
    return json.loads(FIXTURE.read_text("utf-8"))


def test_parse_makes_one_event_per_date() -> None:
    events = parse_feed(_body(), TZ)
    assert [(e.title, e.start.isoformat()) for e in events] == [
        ("Testkoncerten", "2030-02-01T19:30:00+01:00"),
        ("Testkoncerten", "2030-02-02T16:00:00+01:00"),
        ("Gratis Prøvespil", "2030-03-05T12:00:00+01:00"),
    ]
    first, second, third = events
    assert first.kind == "concert" and first.venue == "Musikkens Hus"
    assert first.provider == "musikkens_hus" and not first.own_link
    assert first.url == "https://tickets.example/book?id=1"
    assert second.url == "https://musikkenshus.dk/testkoncerten" and second.own_link
    assert first.price == 320.0 and third.price == 75.0


def test_empty_results_is_fine() -> None:
    assert parse_feed({"results": []}, TZ) == []


@pytest.mark.parametrize("body", [[], {}, {"results": "x"}])
def test_layout_change_raises_clear_error(body: object) -> None:
    with pytest.raises(AdapterError, match="musikkens_hus"):
        parse_feed(body, TZ)


@pytest.mark.asyncio
@respx.mock
async def test_adapter_fetches_and_maps_errors() -> None:
    route = respx.get(url__startswith=FEED_URL.split("?")[0])
    route.mock(return_value=httpx.Response(200, json=_body()))
    async with httpx.AsyncClient() as client:
        assert len(await MusikkensHusAdapter(TZ).fetch(client)) == 3
        route.mock(return_value=httpx.Response(503))
        with pytest.raises(AdapterError, match="HTTP 503"):
            await MusikkensHusAdapter(TZ).fetch(client)
        route.mock(return_value=httpx.Response(200, text="<html>"))
        with pytest.raises(AdapterError, match="non-JSON"):
            await MusikkensHusAdapter(TZ).fetch(client)
