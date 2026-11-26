import json
from datetime import date
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from homeserver.sources.whats_on.opdagdanmark import (
    API_URL,
    OpdagDanmarkAdapter,
    parse_page,
)
from homeserver.sources.whats_on.skraaen import AdapterError

TZ = ZoneInfo("Europe/Copenhagen")
FIX = Path(__file__).parent.parent / "fixtures" / "whats_on"


def _page(name: str = "opdagdanmark_events.json") -> dict[str, Any]:
    return json.loads((FIX / name).read_text("utf-8"))  # type: ignore[no-any-return]


def test_parse_maps_events() -> None:
    concert, market, other = parse_page(_page(), TZ)
    assert concert.kind == "concert" and concert.venue == "Testhuset"
    assert concert.provider == "opdagdanmark" and concert.own_link is False
    assert concert.start.isoformat() == "2030-12-04T20:00:00+01:00"
    assert concert.end is not None and concert.end.isoformat() == "2030-12-04T22:00:00+01:00"
    assert concert.url == "https://example.invalid/event/testkoncert/"
    assert market.kind == "market"
    assert market.end is not None and market.end.isoformat() == "2030-12-20T17:00:00+01:00"
    assert other.kind == "other" and other.start.hour == 0 and other.end is None
    assert other.url is None


def test_layout_change_raises() -> None:
    with pytest.raises(AdapterError, match="opdagdanmark"):
        parse_page({"nothing": 1}, TZ)
    bad = _page()
    bad["items"][0]["start"] = "not-a-date"
    with pytest.raises(AdapterError, match="opdagdanmark"):
        parse_page(bad, TZ)


@pytest.mark.asyncio
@respx.mock
async def test_adapter_pages_and_errors() -> None:
    route = respx.get(url__startswith=API_URL)
    route.side_effect = [
        httpx.Response(200, json=_page()),
        httpx.Response(200, json=_page("opdagdanmark_events_p2.json")),
    ]
    adapter = OpdagDanmarkAdapter(TZ, today=lambda: date(2030, 11, 26))
    async with httpx.AsyncClient() as client:
        events = await adapter.fetch(client)
        assert [e.title for e in events][-1] == "Testteater" and len(events) == 4
        assert route.call_count == 2
        first = route.calls[0].request.url
        assert first.params["page"] == "1" and first.params["from"] == "2030-11-26"
        route.side_effect = None
        route.mock(return_value=httpx.Response(503))
        with pytest.raises(AdapterError, match="HTTP 503"):
            await adapter.fetch(client)
        route.mock(side_effect=httpx.ConnectError("secret-host"))
        with pytest.raises(AdapterError) as exc:
            await adapter.fetch(client)
        assert "secret" not in str(exc.value)
