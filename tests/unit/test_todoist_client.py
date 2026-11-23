from typing import Any

import httpx
import pytest
import respx

from homeserver.sources.todoist.client import TodoistFetchError, TodoistTask, fetch_active_tasks

URL = "https://api.todoist.com/api/v1/tasks"
TOKEN = "s3cret-token-value"  # noqa: S105 - fake test value

SAMPLE: dict[str, Any] = {
    "results": [
        {
            "id": "8001",
            "content": "Buy milk",
            "priority": 4,
            "project_id": "p1",
            "due": {"date": "2026-11-23", "string": "tomorrow"},
        },
        {"id": "8002", "content": "Call mum", "priority": 1, "project_id": "p2", "due": None},
    ],
    "next_cursor": None,
}


async def _fetch() -> list[TodoistTask]:
    async with httpx.AsyncClient() as client:
        return await fetch_active_tasks(client, TOKEN)


async def test_parses_sample_response() -> None:
    with respx.mock:
        respx.get(URL).respond(json=SAMPLE)
        tasks = await _fetch()

    assert tasks == [
        TodoistTask(id="8001", content="Buy milk", due="2026-11-23", priority=4, project_id="p1"),
        TodoistTask(id="8002", content="Call mum", due=None, priority=1, project_id="p2"),
    ]


async def test_prefers_due_datetime_when_present() -> None:
    body = {
        "results": [
            {
                "id": "1",
                "content": "x",
                "priority": 1,
                "project_id": "p",
                "due": {"date": "2026-11-23", "datetime": "2026-11-23T09:00:00Z"},
            }
        ]
    }
    with respx.mock:
        respx.get(URL).respond(json=body)
        tasks = await _fetch()
    assert tasks[0].due == "2026-11-23T09:00:00Z"


async def test_accepts_plain_list_response() -> None:
    with respx.mock:
        respx.get(URL).respond(json=SAMPLE["results"])
        tasks = await _fetch()
    assert [t.id for t in tasks] == ["8001", "8002"]


async def test_sends_bearer_auth_header() -> None:
    with respx.mock:
        route = respx.get(URL).respond(json=SAMPLE)
        await _fetch()
    assert route.calls.last.request.headers["Authorization"] == f"Bearer {TOKEN}"


async def test_follows_pagination_cursor() -> None:
    page1 = {"results": SAMPLE["results"][:1], "next_cursor": "abc"}
    page2 = {"results": SAMPLE["results"][1:], "next_cursor": None}
    with respx.mock:
        route = respx.get(URL).mock(
            side_effect=[httpx.Response(200, json=page1), httpx.Response(200, json=page2)]
        )
        tasks = await _fetch()
    assert [t.id for t in tasks] == ["8001", "8002"]
    assert route.calls.last.request.url.params["cursor"] == "abc"


@pytest.mark.parametrize("status", [401, 403, 500, 503])
async def test_raises_on_error_status_without_token(status: int) -> None:
    with respx.mock:
        respx.get(URL).respond(status_code=status, text=f"denied {TOKEN}")
        with pytest.raises(TodoistFetchError) as info:
            await _fetch()
    assert str(status) in str(info.value)
    assert TOKEN not in str(info.value)


async def test_transport_error_does_not_leak_token() -> None:
    with respx.mock:
        respx.get(URL).mock(side_effect=httpx.ConnectError(f"boom Bearer {TOKEN}"))
        with pytest.raises(TodoistFetchError) as info:
            await _fetch()
    assert TOKEN not in str(info.value)


async def test_raises_on_non_json_body() -> None:
    with respx.mock:
        respx.get(URL).respond(content=b"<html>")
        with pytest.raises(TodoistFetchError):
            await _fetch()


async def test_raises_on_malformed_task() -> None:
    with respx.mock:
        respx.get(URL).respond(json={"results": [{"id": "1"}]})
        with pytest.raises(TodoistFetchError, match="content"):
            await _fetch()
