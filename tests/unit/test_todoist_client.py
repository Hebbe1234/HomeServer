import json
from typing import Any

import httpx
import pytest
import respx

from homeserver.sources.todoist.client import (
    TodoistFetchError,
    TodoistTask,
    TodoistTaskGone,
    TodoistWriteError,
    close_task,
    fetch_active_tasks,
    set_due_date,
)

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


# --- closing a task (the hub's first write) ---------------------------------------------------

CLOSE_URL = "https://api.todoist.com/api/v1/tasks/8001/close"


async def _close(task_id: str = "8001") -> None:
    async with httpx.AsyncClient() as client:
        await close_task(client, TOKEN, task_id)


async def test_close_task_posts_to_the_close_endpoint_with_the_token() -> None:
    with respx.mock:
        route = respx.post(CLOSE_URL).respond(204)
        await _close()

    assert route.call_count == 1
    assert route.calls.last.request.headers["authorization"] == f"Bearer {TOKEN}"


async def test_close_task_quotes_the_task_id_into_the_path() -> None:
    with respx.mock:
        route = respx.post("https://api.todoist.com/api/v1/tasks/a%2Fb%3F/close").respond(204)
        await _close("a/b?")

    assert route.call_count == 1


async def test_close_task_404_means_the_task_is_gone() -> None:
    with respx.mock:
        respx.post(CLOSE_URL).respond(404, text="no such task")
        with pytest.raises(TodoistTaskGone):
            await _close()


@pytest.mark.parametrize("status", [400, 401, 403, 429, 500, 503])
async def test_close_task_errors_never_leak_the_token_or_the_body(status: int) -> None:
    with respx.mock:
        respx.post(CLOSE_URL).respond(status, text=f"boom {TOKEN}")
        with pytest.raises(TodoistWriteError) as caught:
            await _close()

    assert TOKEN not in str(caught.value) and "boom" not in str(caught.value)
    assert str(status) in str(caught.value)


async def test_close_task_network_errors_are_write_errors_without_details() -> None:
    with respx.mock:
        respx.post(CLOSE_URL).mock(side_effect=httpx.ConnectError(f"cannot reach {TOKEN}"))
        with pytest.raises(TodoistWriteError) as caught:
            await _close()

    assert TOKEN not in str(caught.value)
    assert "ConnectError" in str(caught.value)


# --- labels -----------------------------------------------------------------------------------


def _with_labels(labels: object) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": "1",
        "content": "x",
        "priority": 1,
        "project_id": "p",
        "due": None,
    }
    if labels is not _MISSING:
        item["labels"] = labels
    return {"results": [item], "next_cursor": None}


_MISSING = object()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (["gemt", "Home"], ["gemt", "Home"]),
        ([], []),
        (_MISSING, []),
        (None, []),
        ("gemt", []),  # not a list: ignored, never a crash
        (["gemt", 3, None], ["gemt"]),  # only strings are labels
    ],
)
async def test_labels_are_parsed_defensively(raw: object, expected: list[str]) -> None:
    with respx.mock:
        respx.get(URL).respond(json=_with_labels(raw))
        tasks = await _fetch()

    assert tasks[0].labels == expected


async def test_flags_recurring_due() -> None:
    body = {
        "results": [
            {
                "id": "1",
                "content": "x",
                "priority": 1,
                "project_id": "p",
                "due": {"date": "2026-11-23", "is_recurring": True},
            }
        ]
    }
    with respx.mock:
        respx.get(URL).respond(json=body)
        tasks = await _fetch()
    assert tasks[0].recurring is True


# --- due date ---------------------------------------------------------------------------------


async def _set_due(task_id: str = "8001") -> None:
    async with httpx.AsyncClient() as client:
        await set_due_date(client, TOKEN, task_id, "2026-12-05")


async def test_set_due_date_posts_only_the_due_date() -> None:
    with respx.mock:
        route = respx.post("https://api.todoist.com/api/v1/tasks/8001").respond(200, json={})
        await _set_due()

    assert json.loads(route.calls.last.request.content) == {"due_date": "2026-12-05"}
    assert route.calls.last.request.headers["authorization"] == f"Bearer {TOKEN}"


async def test_set_due_date_404_means_the_task_is_gone() -> None:
    with respx.mock:
        respx.post("https://api.todoist.com/api/v1/tasks/8001").respond(404)
        with pytest.raises(TodoistTaskGone):
            await _set_due()


@pytest.mark.parametrize("status", [400, 500, 503])
async def test_set_due_date_failures_are_write_errors_without_the_body(status: int) -> None:
    with respx.mock:
        respx.post("https://api.todoist.com/api/v1/tasks/8001").respond(status, text=TOKEN)
        with pytest.raises(TodoistWriteError) as caught:
            await _set_due()

    assert TOKEN not in str(caught.value)
    assert str(status) in str(caught.value)


def _with_duration(duration: object) -> dict[str, Any]:
    item: dict[str, Any] = {"id": "1", "content": "x", "priority": 1, "project_id": "p"}
    if duration is not ...:
        item["duration"] = duration
    return {"results": [item]}


@pytest.mark.parametrize(
    ("duration", "expected"),
    [
        ({"amount": 45, "unit": "minute"}, 45),
        ({"amount": 2, "unit": "day"}, None),
        (..., None),
        (None, None),
        ({"amount": 0, "unit": "minute"}, None),
        ({"amount": "x", "unit": "minute"}, None),
        ("junk", None),
    ],
)
async def test_parses_duration_minutes(duration: object, expected: int | None) -> None:
    with respx.mock:
        respx.get(URL).respond(json=_with_duration(duration))
        tasks = await _fetch()
    assert tasks[0].duration_minutes == expected


async def test_create_task_sends_label_description_and_due_date() -> None:
    from homeserver.sources.todoist.client import create_task

    with respx.mock:
        route = respx.post(URL).respond(json={"id": "9001"})
        async with httpx.AsyncClient() as client:
            task_id = await create_task(
                client,
                TOKEN,
                "Hent reservation",
                "hub-key: reservation-ready:1",
                project_id="p9",
                labels=["hub"],
                due_date="2026-12-20",
            )
    assert task_id == "9001"
    assert json.loads(route.calls.last.request.content) == {
        "content": "Hent reservation",
        "description": "hub-key: reservation-ready:1",
        "project_id": "p9",
        "labels": ["hub"],
        "due_date": "2026-12-20",
    }


async def test_create_task_sends_duration_in_minutes() -> None:
    from homeserver.sources.todoist.client import create_task

    with respx.mock:
        route = respx.post(URL).respond(json={"id": "9002"})
        async with httpx.AsyncClient() as client:
            await create_task(client, TOKEN, "x", due_date="2026-12-20", duration_minutes=10)
    body = json.loads(route.calls.last.request.content)
    assert body["duration"] == 10
    assert body["duration_unit"] == "minute"


async def test_create_task_error_hides_token() -> None:
    from homeserver.sources.todoist.client import create_task

    with respx.mock:
        respx.post(URL).respond(500, text=f"boom {TOKEN}")
        async with httpx.AsyncClient() as client:
            with pytest.raises(TodoistWriteError) as err:
                await create_task(client, TOKEN, "x", labels=["hub"])
    assert TOKEN not in str(err.value)


async def test_close_task_posts_to_close_and_404_is_gone() -> None:
    with respx.mock:
        ok = respx.post(f"{URL}/77/close").respond(204)
        respx.post(f"{URL}/78/close").respond(404)
        async with httpx.AsyncClient() as client:
            await close_task(client, TOKEN, "77")
            with pytest.raises(TodoistTaskGone):
                await close_task(client, TOKEN, "78")
    assert ok.called


async def test_description_is_parsed_and_hub_tasks_found_by_key() -> None:
    from homeserver.sources.todoist.client import hub_tasks_by_key

    body = {
        "results": [
            {
                "id": "1",
                "content": "a",
                "priority": 1,
                "project_id": "p",
                "labels": ["hub"],
                "description": "Noter\nhub-key: backup-old",
            },
            {
                "id": "2",
                "content": "b",
                "priority": 1,
                "project_id": "p",
                "labels": [],
                "description": "hub-key: loan-due:1:2026-12-20",
            },
            {"id": "3", "content": "c", "priority": 1, "project_id": "p"},
        ]
    }
    with respx.mock:
        respx.get(URL).respond(json=body)
        tasks = await _fetch()
    assert tasks[0].description.endswith("hub-key: backup-old")
    assert tasks[2].description == ""
    assert set(hub_tasks_by_key(tasks)) == {"backup-old"}  # needs the hub label


async def test_add_comment_posts_task_id_and_content() -> None:
    from homeserver.sources.todoist.client import TODOIST_COMMENTS_URL, add_comment

    with respx.mock:
        route = respx.post(TODOIST_COMMENTS_URL).respond(json={"id": "c1"})
        async with httpx.AsyncClient() as client:
            comment_id = await add_comment(client, TOKEN, "42", "Lektie: svar")
    assert comment_id == "c1"
    request = route.calls.last.request
    assert json.loads(request.content) == {"task_id": "42", "content": "Lektie: svar"}
    assert request.headers["Authorization"] == f"Bearer {TOKEN}"


async def test_add_comment_errors_are_typed_and_hide_the_token() -> None:
    from homeserver.sources.todoist.client import (
        TODOIST_COMMENTS_URL,
        TodoistTaskGone,
        TodoistWriteError,
        add_comment,
    )

    async with httpx.AsyncClient() as client:
        with respx.mock:
            respx.post(TODOIST_COMMENTS_URL).respond(404)
            with pytest.raises(TodoistTaskGone):
                await add_comment(client, TOKEN, "42", "x")
        with respx.mock:
            respx.post(TODOIST_COMMENTS_URL).respond(500)
            with pytest.raises(TodoistWriteError, match="HTTP 500") as err:
                await add_comment(client, TOKEN, "42", "x")
        with respx.mock:
            respx.post(TODOIST_COMMENTS_URL).respond(json={"nope": 1})
            with pytest.raises(TodoistWriteError, match="no comment id"):
                await add_comment(client, TOKEN, "42", "x")
    assert TOKEN not in str(err.value)
