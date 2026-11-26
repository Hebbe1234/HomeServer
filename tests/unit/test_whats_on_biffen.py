import json
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from homeserver.sources.whats_on.biffen import FEED_URL, BiffenAdapter, parse_feed
from homeserver.sources.whats_on.skraaen import AdapterError

TZ = ZoneInfo("Europe/Copenhagen")
FIXTURE = Path(__file__).parent.parent / "fixtures" / "whats_on" / "biffen_ebillet_events.json"


def _body() -> dict:
    return json.loads(FIXTURE.read_text("utf-8"))


def test_parse_keeps_only_biffen_visible_screenings() -> None:
    events = parse_feed(_body(), TZ)
    assert [e.title for e in events] == ["Testfilmen", "Dybden"]
    first, second = events
    assert first.kind == "film" and first.venue == "Biffen" and first.provider == "biffen"
    assert first.start.isoformat() == "2030-01-10T18:15:00+01:00"
    assert first.end == first.start + timedelta(hours=1, minutes=50)
    assert first.url == "https://biffen.eu/filmdetaljer?movieId=9001"
    assert first.price == 100.0 and first.three_d is False
    assert second.three_d is True


def test_parse_skips_bad_rows() -> None:
    body = _body()
    body["events"] = ["x", {"_organizerNo": 168, "_movieNo": 9001, "dateTime": "nope"}]
    assert parse_feed(body, TZ) == []


@pytest.mark.parametrize(
    "body",
    [[], {"events": []}, {"organizers": [], "movies": [], "events": []}],
)
def test_layout_change_raises_clear_error(body: object) -> None:
    with pytest.raises(AdapterError, match="biffen"):
        parse_feed(body, TZ)


@pytest.mark.asyncio
@respx.mock
async def test_adapter_fetches_and_maps_errors() -> None:
    route = respx.get(url__startswith=FEED_URL.split("?")[0])
    route.mock(return_value=httpx.Response(200, json=_body()))
    async with httpx.AsyncClient() as client:
        assert len(await BiffenAdapter(TZ).fetch(client)) == 2
        route.mock(return_value=httpx.Response(503))
        with pytest.raises(AdapterError, match="HTTP 503"):
            await BiffenAdapter(TZ).fetch(client)
        route.mock(return_value=httpx.Response(200, text="<html>"))
        with pytest.raises(AdapterError, match="non-JSON"):
            await BiffenAdapter(TZ).fetch(client)
        route.mock(side_effect=httpx.ConnectError("secret-host"))
        with pytest.raises(AdapterError) as exc:
            await BiffenAdapter(TZ).fetch(client)
        assert "secret" not in str(exc.value)
