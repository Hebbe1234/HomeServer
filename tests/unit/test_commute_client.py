import json
from pathlib import Path

import httpx
import pytest
import respx

from homeserver.sources.commute.client import CommuteFetchError, DriveTime, fetch_drive_time

KEY = "sekrit-key-123"
ORIGIN = "57.0488,9.9217"
DEST = "57.1234,10.0456"
URL = f"https://api.tomtom.com/routing/1/calculateRoute/{ORIGIN}:{DEST}/json"
FIXTURE = json.loads(Path("tests/fixtures/commute/route.json").read_text())


async def _fetch() -> DriveTime:
    async with httpx.AsyncClient() as client:
        return await fetch_drive_time(client, KEY, ORIGIN, DEST)


async def test_parses_fixture_and_sends_params() -> None:
    with respx.mock:
        route = respx.get(URL).respond(json=FIXTURE)
        result = await _fetch()
    assert result == DriveTime(travel_seconds=1260, no_traffic_seconds=1080, delay_seconds=180)
    params = route.calls.last.request.url.params
    assert params["key"] == KEY
    assert params["traffic"] == "true"
    assert params["departAt"] == "now"
    assert params["computeTravelTimeFor"] == "all"


@pytest.mark.parametrize("status", [403, 429, 500])
async def test_http_errors_hide_secrets(status: int) -> None:
    with respx.mock:
        respx.get(URL).respond(status)
        with pytest.raises(CommuteFetchError) as info:
            await _fetch()
    assert str(status) in str(info.value)
    assert KEY not in str(info.value)
    assert "57.0488" not in str(info.value)


async def test_transport_error_hides_secrets() -> None:
    with respx.mock:
        respx.get(URL).mock(side_effect=httpx.ConnectError(f"boom {KEY} {ORIGIN}"))
        with pytest.raises(CommuteFetchError) as info:
            await _fetch()
    assert KEY not in str(info.value)
    assert "57.0488" not in str(info.value)


async def test_non_json_body() -> None:
    with respx.mock:
        respx.get(URL).respond(content=b"<html>nope</html>")
        with pytest.raises(CommuteFetchError, match="non-JSON"):
            await _fetch()


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"routes": []},
        {"routes": [{}]},
        {"routes": [{"summary": {"travelTimeInSeconds": 5}}]},
        {
            "routes": [
                {
                    "summary": {
                        "travelTimeInSeconds": "x",
                        "noTrafficTravelTimeInSeconds": 1,
                        "trafficDelayInSeconds": 0,
                    }
                }
            ]
        },
        [],
    ],
)
async def test_missing_or_bad_fields(body: object) -> None:
    with respx.mock:
        respx.get(URL).respond(json=body)
        with pytest.raises(CommuteFetchError):
            await _fetch()
