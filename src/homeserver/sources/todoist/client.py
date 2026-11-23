from dataclasses import dataclass

import httpx

TODOIST_TASKS_URL = "https://api.todoist.com/api/v1/tasks"
TIMEOUT_SECONDS = 10.0
MAX_PAGES = 50  # safety net against a cursor that never ends


class TodoistFetchError(Exception):
    """Todoist could not be reached or returned an unusable response."""


@dataclass(frozen=True)
class TodoistTask:
    id: str
    content: str
    due: str | None  # ISO date, or datetime when the task has a time
    priority: int  # 1 (normal) .. 4 (urgent), as in the Todoist API
    project_id: str


async def fetch_active_tasks(client: httpx.AsyncClient, token: str) -> list[TodoistTask]:
    """All active (not completed) tasks, following pagination."""
    headers = {"Authorization": f"Bearer {token}"}
    tasks: list[TodoistTask] = []
    cursor: str | None = None
    for _ in range(MAX_PAGES):
        params = {"cursor": cursor} if cursor else None
        try:
            response = await client.get(TODOIST_TASKS_URL, headers=headers, params=params)
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            raise TodoistFetchError(
                f"todoist request failed: HTTP {exc.response.status_code}"
            ) from None
        except httpx.HTTPError as exc:
            # The chained exception text may echo request details, so it is not kept.
            raise TodoistFetchError(f"todoist request failed: {type(exc).__name__}") from None
        except ValueError:
            raise TodoistFetchError("todoist returned a non-JSON body") from None
        items, cursor = _page(body)
        tasks.extend(_parse_task(item) for item in items)
        if not cursor:
            return tasks
    raise TodoistFetchError("todoist pagination did not terminate")


def _page(body: object) -> tuple[list[object], str | None]:
    if isinstance(body, list):
        return body, None
    if isinstance(body, dict) and isinstance(body.get("results"), list):
        cursor = body.get("next_cursor")
        return body["results"], cursor if isinstance(cursor, str) else None
    raise TodoistFetchError("todoist response has no task list")


def _parse_task(item: object) -> TodoistTask:
    if not isinstance(item, dict):
        raise TodoistFetchError("todoist task is not an object")
    missing = [k for k in ("id", "content", "priority", "project_id") if item.get(k) is None]
    if missing:
        raise TodoistFetchError(f"todoist task missing fields: {', '.join(missing)}")
    due = item.get("due")
    due_text: str | None = None
    if isinstance(due, dict):
        value = due.get("datetime") or due.get("date")
        due_text = str(value) if value else None
    try:
        return TodoistTask(
            id=str(item["id"]),
            content=str(item["content"]),
            due=due_text,
            priority=int(item["priority"]),
            project_id=str(item["project_id"]),
        )
    except (TypeError, ValueError) as exc:
        raise TodoistFetchError(f"todoist task has malformed fields: {exc}") from exc
