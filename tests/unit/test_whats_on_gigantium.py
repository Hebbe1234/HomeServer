import json
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from homeserver.sources.whats_on.gigantium import EVENTS_URL, GigantiumAdapter, parse_events
from homeserver.sources.whats_on.skraaen import AdapterError

TZ = ZoneInfo("Europe/Copenhagen")
FIXTURE = Path(__file__).parent.parent / "fixtures" / "whats_on" / "gigantium_events.json"


def _body() -> dict[str, Any]:
    body: dict[str, Any] = json.loads(FIXTURE.read_text("utf-8"))
    return body


def test_parse_skips_facility_activities_and_maps_kinds() -> None:
    events = parse_events(_body(), TZ)
    assert [e.title for e in events] == ["Testholdet vs. Gæsterne", "Testkoncert \u2013 Julen"]
    match, concert = events
    assert match.kind == "sport" and match.venue == "Gigantium"
    assert match.start.isoformat() == "2030-12-30T19:30:00+01:00"
    assert match.end is not None and match.end.isoformat() == "2030-12-30T22:00:00+01:00"
    assert match.provider == "gigantium"
    assert concert.kind == "other" and concert.end is None  # end == start is no end


def test_bad_shape_raises_clear_error() -> None:
    with pytest.raises(AdapterError, match="gigantium"):
        parse_events({"nope": []}, TZ)
    body = _body()
    body["events"][0]["start_date"] = "soon"
    with pytest.raises(AdapterError, match="gigantium"):
        parse_events(body, TZ)


@pytest.mark.asyncio
@respx.mock
async def test_adapter_fetches_and_maps_errors() -> None:
    route = respx.get(url__startswith=EVENTS_URL)
    route.mock(return_value=httpx.Response(200, json=_body()))
    async with httpx.AsyncClient() as client:
        assert len(await GigantiumAdapter(TZ).fetch(client)) == 2
        assert "start_date=" in str(route.calls.last.request.url)
        route.mock(return_value=httpx.Response(503))
        with pytest.raises(AdapterError, match="HTTP 503"):
            await GigantiumAdapter(TZ).fetch(client)
        route.mock(return_value=httpx.Response(200, text="<html>challenge</html>"))
        with pytest.raises(AdapterError, match="gigantium"):
            await GigantiumAdapter(TZ).fetch(client)
        route.mock(side_effect=httpx.ConnectError("secret-host"))
        with pytest.raises(AdapterError) as exc:
            await GigantiumAdapter(TZ).fetch(client)
        assert "secret" not in str(exc.value)
