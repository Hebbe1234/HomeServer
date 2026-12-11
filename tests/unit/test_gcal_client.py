from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx

from homeserver.sources.gcal.client import (
    GcalAuthError,
    GcalEvent,
    GcalFetchError,
    fetch_events,
    refresh_access_token,
)

TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105
EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
SECRET = "client-secret-value"  # noqa: S105 - fake test value
REFRESH = "refresh-token-value"
ACCESS = "access-token-value"
NOW = datetime(2026, 11, 23, 8, 0, tzinfo=UTC)


async def _refresh() -> str:
    async with httpx.AsyncClient() as client:
        return await refresh_access_token(client, "cid", SECRET, REFRESH)


async def _events(days: int = 7) -> list[GcalEvent]:
    async with httpx.AsyncClient() as client:
        return await fetch_events(client, ACCESS, NOW, days)


async def test_refresh_returns_access_token() -> None:
    with respx.mock:
        route = respx.post(TOKEN_URL).respond(json={"access_token": ACCESS, "expires_in": 3599})
        assert await _refresh() == ACCESS
    body = route.calls[0].request.content.decode()
    assert "grant_type=refresh_token" in body
    assert "client_id=cid" in body


@pytest.mark.parametrize("status", [400, 401])
async def test_refresh_invalid_grant_is_an_auth_error_without_leaking(status: int) -> None:
    with respx.mock:
        respx.post(TOKEN_URL).respond(
            status,
            json={"error": "invalid_grant", "error_description": f"{SECRET} {REFRESH}"},
        )
        with pytest.raises(GcalAuthError) as info:
            await _refresh()
    assert "invalid_grant" in str(info.value)
    assert SECRET not in str(info.value)
    assert REFRESH not in str(info.value)


async def test_refresh_server_error_is_a_fetch_error() -> None:
    with respx.mock:
        respx.post(TOKEN_URL).respond(503)
        with pytest.raises(GcalFetchError) as info:
            await _refresh()
    assert not isinstance(info.value, GcalAuthError)


async def test_refresh_network_error_does_not_leak() -> None:
    with respx.mock:
        respx.post(TOKEN_URL).mock(side_effect=httpx.ConnectError(f"boom {SECRET}"))
        with pytest.raises(GcalFetchError) as info:
            await _refresh()
    assert SECRET not in str(info.value)


async def test_refresh_without_access_token_is_an_error() -> None:
    with respx.mock:
        respx.post(TOKEN_URL).respond(json={"expires_in": 1})
        with pytest.raises(GcalFetchError):
            await _refresh()


SAMPLE: dict[str, Any] = {
    "items": [
        {
            "id": "e1",
            "summary": "Standup",
            "start": {"dateTime": "2026-11-23T09:00:00+01:00"},
            "end": {"dateTime": "2026-11-23T09:15:00+01:00"},
        },
        {
            "id": "e2",
            "summary": "Birthday",
            "start": {"date": "2026-11-24"},
            "end": {"date": "2026-11-25"},
        },
        {
            "id": "e3",
            "start": {"dateTime": "2026-11-25T10:00:00Z"},
            "end": {"dateTime": "2026-11-25T11:00:00Z"},
        },
    ]
}


async def test_parses_timed_all_day_and_untitled_events() -> None:
    with respx.mock:
        respx.get(EVENTS_URL).respond(json=SAMPLE)
        events = await _events()
    assert events == [
        GcalEvent("e1", "Standup", "2026-11-23T09:00:00+01:00", "2026-11-23T09:15:00+01:00", False),
        GcalEvent("e2", "Birthday", "2026-11-24", "2026-11-25", True),
        GcalEvent("e3", "(no title)", "2026-11-25T10:00:00Z", "2026-11-25T11:00:00Z", False),
    ]


async def test_request_window_and_auth_header() -> None:
    with respx.mock:
        route = respx.get(EVENTS_URL).respond(json={"items": []})
        await _events(days=3)
    request = route.calls[0].request
    assert request.headers["Authorization"] == f"Bearer {ACCESS}"
    params = request.url.params
    assert params["singleEvents"] == "true"
    assert params["orderBy"] == "startTime"
    assert params["timeMin"] == "2026-11-23T08:00:00Z"
    assert params["timeMax"] == "2026-11-26T08:00:00Z"


async def test_follows_pagination() -> None:
    with respx.mock:
        route = respx.get(EVENTS_URL)
        route.side_effect = [
            httpx.Response(200, json={"items": SAMPLE["items"][:1], "nextPageToken": "p2"}),
            httpx.Response(200, json={"items": SAMPLE["items"][1:2]}),
        ]
        events = await _events()
    assert [e.id for e in events] == ["e1", "e2"]
    assert route.calls[1].request.url.params["pageToken"] == "p2"


async def test_events_401_is_an_auth_error_without_leaking() -> None:
    with respx.mock:
        respx.get(EVENTS_URL).respond(401, json={"error": {"message": ACCESS}})
        with pytest.raises(GcalAuthError) as info:
            await _events()
    assert ACCESS not in str(info.value)


async def test_events_server_error_and_bad_body_are_fetch_errors() -> None:
    with respx.mock:
        respx.get(EVENTS_URL).respond(500)
        with pytest.raises(GcalFetchError):
            await _events()
    with respx.mock:
        respx.get(EVENTS_URL).respond(200, text="not json")
        with pytest.raises(GcalFetchError):
            await _events()
    with respx.mock:
        respx.get(EVENTS_URL).respond(json={"items": [{"id": "x", "start": {}, "end": {}}]})
        with pytest.raises(GcalFetchError):
            await _events()


def _page(ids: list[str], token: str | None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "items": [
            {
                "id": i,
                "summary": f"event {i}",
                "start": {"dateTime": "2025-01-02T09:00:00+01:00"},
                "end": {"dateTime": "2025-01-02T10:00:00+01:00"},
            }
            for i in ids
        ]
    }
    if token is not None:
        body["nextPageToken"] = token
    return body


async def test_explicit_window_pages_through_history() -> None:
    start = datetime(2024, 11, 23, tzinfo=UTC)
    with respx.mock:
        route = respx.get(EVENTS_URL).mock(
            side_effect=[
                httpx.Response(200, json=_page(["a", "b"], "p2")),
                httpx.Response(200, json=_page(["c"], "p3")),
                httpx.Response(200, json=_page(["d"], None)),
            ]
        )
        async with httpx.AsyncClient() as client:
            events = await fetch_events(client, ACCESS, NOW, 0, time_min=start, time_max=NOW)
    assert [e.id for e in events] == ["a", "b", "c", "d"]
    first = route.calls[0].request.url.params
    assert first["timeMin"] == "2024-11-23T00:00:00Z"
    assert first["timeMax"] == "2026-11-23T08:00:00Z"
    assert first["singleEvents"] == "true"
    assert route.calls[1].request.url.params["pageToken"] == "p2"


async def test_default_page_limit_is_unchanged_and_overridable() -> None:
    endless = httpx.Response(200, json=_page(["a"], "again"))
    with respx.mock:
        route = respx.get(EVENTS_URL).mock(return_value=endless)
        async with httpx.AsyncClient() as client:
            with pytest.raises(GcalFetchError, match="did not terminate"):
                await fetch_events(client, ACCESS, NOW, 7)
            assert route.call_count == 20
            with pytest.raises(GcalFetchError, match="did not terminate"):
                await fetch_events(client, ACCESS, NOW, 7, max_pages=30)
            assert route.call_count == 50


SERIES_BODY = {
    "items": [
        {
            "id": "s1_20261101T090000Z",
            "recurringEventId": "s1",
            "status": "cancelled",
            "originalStartTime": {"dateTime": "2026-11-01T09:00:00Z"},
        },
        {
            "id": "s1_20261108T090000Z",
            "recurringEventId": "s1",
            "status": "confirmed",
            "originalStartTime": {"dateTime": "2026-11-08T09:00:00Z"},
            "start": {"dateTime": "2026-11-08T11:00:00Z"},
            "end": {"dateTime": "2026-11-08T12:00:00Z"},
        },
        {
            "id": "s1_20261115T090000Z",
            "recurringEventId": "s1",
            "status": "confirmed",
            "originalStartTime": {"dateTime": "2026-11-15T09:00:00Z"},
            "start": {"dateTime": "2026-11-15T09:00:00Z"},
            "end": {"dateTime": "2026-11-15T10:00:00Z"},
        },
        {
            "id": "plain",
            "status": "confirmed",
            "start": {"dateTime": "2026-11-10T09:00:00Z"},
            "end": {"dateTime": "2026-11-10T10:00:00Z"},
        },
    ]
}


async def test_series_instances_report_cancelled_and_moved_and_skip_plain_events() -> None:
    from homeserver.sources.gcal.client import fetch_series_instances

    with respx.mock:
        route = respx.get(EVENTS_URL).respond(json=SERIES_BODY)
        async with httpx.AsyncClient() as client:
            found = await fetch_series_instances(client, ACCESS, NOW, 56)
    params = route.calls[0].request.url.params
    assert params["showDeleted"] == "true"
    assert params["singleEvents"] == "true"
    assert params["timeMin"] == "2026-09-28T08:00:00Z"
    assert [(i.id, i.status, i.start) for i in found] == [
        ("s1_20261101T090000Z", "cancelled", None),
        ("s1_20261108T090000Z", "moved", "2026-11-08T11:00:00Z"),
        ("s1_20261115T090000Z", "confirmed", "2026-11-15T09:00:00Z"),
    ]
    assert found[0].series_id == "s1"
    assert found[0].original_start == "2026-11-01T09:00:00Z"
