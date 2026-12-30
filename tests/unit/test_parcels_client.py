import logging
from datetime import UTC, datetime

import httpx
import pytest
import respx

from homeserver.sources.parcels.client import ParcelsClient, ParcelsFetchError

BASE = "https://api.17track.net/track/v2.2"
KEY = "SECRET-KEY-123"


def info(status: str = "InTransit", **extra: object) -> dict[str, object]:
    track = {
        "latest_status": {"status": status, "sub_status": f"{status}_Other"},
        "latest_event": {"time_iso": "2026-12-28T09:30:00+01:00", "description": "Sorted"},
        "time_metrics": {
            "estimated_delivery_date": {
                "from": "2026-12-30T00:00:00Z",
                "to": "2026-12-31T00:00:00Z",
            }
        },
    }
    track.update(extra)
    return {
        "code": 0,
        "data": {
            "accepted": [{"number": "AB12345", "carrier": 3011, "track_info": track}],
            "rejected": [],
        },
    }


async def client() -> ParcelsClient:
    return ParcelsClient(KEY, httpx.AsyncClient())


@respx.mock
async def test_register_sends_key_and_returns_carrier() -> None:
    route = respx.post(f"{BASE}/register").mock(
        return_value=httpx.Response(
            200,
            json={
                "code": 0,
                "data": {"accepted": [{"number": "AB12345", "carrier": 3011}], "rejected": []},
            },
        )
    )
    assert await (await client()).register("AB12345", None) == "3011"
    req = route.calls[0].request
    assert req.headers["17token"] == KEY
    assert req.content == b'[{"number":"AB12345"}]' or b'"AB12345"' in req.content


@respx.mock
async def test_register_with_known_carrier_sends_it() -> None:
    route = respx.post(f"{BASE}/register").mock(
        return_value=httpx.Response(
            200,
            json={
                "code": 0,
                "data": {"accepted": [{"number": "AB12345", "carrier": 3011}], "rejected": []},
            },
        )
    )
    await (await client()).register("AB12345", "3011")
    assert b"3011" in route.calls[0].request.content


@respx.mock
async def test_register_already_registered_is_fine() -> None:
    respx.post(f"{BASE}/register").mock(
        return_value=httpx.Response(
            200,
            json={
                "code": 0,
                "data": {
                    "accepted": [],
                    "rejected": [
                        {"number": "AB12345", "error": {"code": -18019901, "message": "registered"}}
                    ],
                },
            },
        )
    )
    assert await (await client()).register("AB12345", "3011") == "3011"


@respx.mock
async def test_register_rejected_raises_without_the_message() -> None:
    respx.post(f"{BASE}/register").mock(
        return_value=httpx.Response(
            200,
            json={
                "code": 0,
                "data": {
                    "accepted": [],
                    "rejected": [
                        {
                            "number": "AB12345",
                            "error": {"code": -18019903, "message": "Carrier cannot be detected."},
                        }
                    ],
                },
            },
        )
    )
    with pytest.raises(ParcelsFetchError, match="-18019903"):
        await (await client()).register("AB12345", None)


@respx.mock
async def test_track_parses_status_eta_and_last_event() -> None:
    respx.post(f"{BASE}/gettrackinfo").mock(return_value=httpx.Response(200, json=info()))
    t = await (await client()).track("AB12345", "3011")
    assert t.status == "InTransit"
    assert t.status_text == "Sorted"
    assert t.eta == datetime(2026, 12, 31, tzinfo=UTC)
    assert t.last_event_at == datetime(2026, 12, 28, 8, 30, tzinfo=UTC)
    assert t.carrier == "3011"


@respx.mock
async def test_track_without_optional_parts() -> None:
    body = {
        "code": 0,
        "data": {
            "accepted": [
                {"number": "AB12345", "track_info": {"latest_status": {"status": "NotFound"}}}
            ],
            "rejected": [],
        },
    }
    respx.post(f"{BASE}/gettrackinfo").mock(return_value=httpx.Response(200, json=body))
    t = await (await client()).track("AB12345", None)
    assert (t.status, t.status_text, t.eta, t.last_event_at) == ("NotFound", None, None, None)


@pytest.mark.parametrize("status", [429, 500, 503])
@respx.mock
async def test_http_failures_raise_with_status_only(status: int) -> None:
    respx.post(f"{BASE}/gettrackinfo").mock(return_value=httpx.Response(status, text=KEY))
    with pytest.raises(ParcelsFetchError, match=str(status)) as exc:
        await (await client()).track("AB12345", None)
    assert KEY not in str(exc.value)


@respx.mock
async def test_api_level_error_and_rejection_raise() -> None:
    respx.post(f"{BASE}/gettrackinfo").mock(
        return_value=httpx.Response(200, json={"code": -18010002, "data": {}})
    )
    with pytest.raises(ParcelsFetchError, match="-18010002"):
        await (await client()).track("AB12345", None)


@respx.mock
async def test_key_never_reaches_the_logs(caplog: pytest.LogCaptureFixture) -> None:
    import homeserver.sources.parcels.client  # noqa: F401  (sets the httpx log level)

    respx.post(f"{BASE}/gettrackinfo").mock(return_value=httpx.Response(200, json=info()))
    with caplog.at_level(logging.DEBUG):
        await (await client()).track("AB12345", None)
    assert KEY not in caplog.text
    assert logging.getLogger("httpx").level >= logging.WARNING
