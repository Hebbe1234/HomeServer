import json
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from homeserver.sources.whats_on.akkc import AJAX_URL, AkkcAdapter, parse_events
from homeserver.sources.whats_on.skraaen import AdapterError

TZ = ZoneInfo("Europe/Copenhagen")
FIXTURE = Path(__file__).parent.parent / "fixtures" / "whats_on" / "akkc_events.json"


def _body() -> dict[str, Any]:
    body: dict[str, Any] = json.loads(FIXTURE.read_text("utf-8"))
    return body


def test_parse_maps_kinds_venue_price_and_time() -> None:
    events = parse_events(_body(), TZ)
    assert [e.title for e in events] == [
        "Testkomikeren & Co",
        "Julekoncerten",
        "Boligmessen",
        "Testmusicalen",
    ]
    comic, concert, fair, musical = events
    assert comic.kind == "theatre" and comic.price == 289.0
    assert comic.venue == "Aalborg Kongres & Kultur Center: Testhallen"
    assert comic.start.isoformat() == "2030-01-01T20:00:00+01:00"
    assert comic.provider == "akkc" and comic.url == "https://example.invalid/event/testkomikeren/"
    assert concert.kind == "concert" and concert.price is None
    assert concert.venue == "Aalborg Kongres & Kultur Center"
    assert concert.start.isoformat() == "2030-06-02T19:00:00+02:00"
    assert fair.kind == "other"
    assert musical.kind == "theatre"  # theatre genres win over a concert tag


def test_bad_shape_raises_clear_error() -> None:
    with pytest.raises(AdapterError, match="akkc"):
        parse_events({"success": False}, TZ)
    body = _body()
    del body["data"]["events"][0]["next_ts"]
    with pytest.raises(AdapterError, match="akkc"):
        parse_events(body, TZ)


@pytest.mark.asyncio
@respx.mock
async def test_adapter_fetches_and_maps_errors() -> None:
    route = respx.get(url__startswith=AJAX_URL)
    route.mock(return_value=httpx.Response(200, json=_body()))
    async with httpx.AsyncClient() as client:
        assert len(await AkkcAdapter(TZ).fetch(client)) == 4
        assert "action=bbh_filter_events" in str(route.calls.last.request.url)
        route.mock(return_value=httpx.Response(503))
        with pytest.raises(AdapterError, match="HTTP 503"):
            await AkkcAdapter(TZ).fetch(client)
        route.mock(return_value=httpx.Response(200, text="<html>challenge</html>"))
        with pytest.raises(AdapterError, match="akkc"):
            await AkkcAdapter(TZ).fetch(client)
        route.mock(side_effect=httpx.ConnectError("secret-host"))
        with pytest.raises(AdapterError) as exc:
            await AkkcAdapter(TZ).fetch(client)
        assert "secret" not in str(exc.value)
