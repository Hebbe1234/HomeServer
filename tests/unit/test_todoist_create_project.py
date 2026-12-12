import httpx
import respx

from homeserver.sources.todoist.client import TODOIST_TASKS_URL, create_task


async def test_create_task_without_project_has_no_project_id() -> None:
    with respx.mock() as mock:
        route = mock.post(TODOIST_TASKS_URL).mock(
            return_value=httpx.Response(200, json={"id": "9"})
        )
        async with httpx.AsyncClient() as client:
            assert await create_task(client, "tok", "milk 2 l") == "9"
    assert route.calls.last.request.read() == b'{"content":"milk 2 l"}'


async def test_create_task_with_project_id() -> None:
    with respx.mock() as mock:
        route = mock.post(TODOIST_TASKS_URL).mock(
            return_value=httpx.Response(200, json={"id": "9"})
        )
        async with httpx.AsyncClient() as client:
            await create_task(client, "tok", "milk", project_id="p1")
    assert b'"project_id":"p1"' in route.calls.last.request.read()
