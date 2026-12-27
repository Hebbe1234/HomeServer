import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import httpx

TODOIST_TASKS_URL = "https://api.todoist.com/api/v1/tasks"
TODOIST_COMMENTS_URL = "https://api.todoist.com/api/v1/comments"
TIMEOUT_SECONDS = 10.0
MAX_PAGES = 50  # safety net against a cursor that never ends


class TodoistFetchError(Exception):
    """Todoist could not be reached or returned an unusable response."""


class TodoistWriteError(Exception):
    """A change to Todoist failed. The message never contains the token or a response body."""


class TodoistTaskGone(TodoistWriteError):
    """Todoist does not know the task (already completed or deleted there)."""


@dataclass(frozen=True)
class TodoistTask:
    id: str
    content: str
    due: str | None  # ISO date, or datetime when the task has a time
    priority: int  # 1 (normal) .. 4 (urgent), as in the Todoist API
    project_id: str
    labels: list[str] = field(default_factory=list)  # Todoist label names
    recurring: bool = False  # the due date repeats; completing it moves the date on
    duration_minutes: int | None = None  # Todoist duration in minutes; day units are ignored
    description: str = ""  # free text; hub-made tasks carry `hub-key: <key>` here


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
    recurring = isinstance(due, dict) and due.get("is_recurring") is True
    try:
        return TodoistTask(
            id=str(item["id"]),
            content=str(item["content"]),
            due=due_text,
            priority=int(item["priority"]),
            project_id=str(item["project_id"]),
            labels=_labels(item.get("labels")),
            recurring=recurring,
            duration_minutes=_duration_minutes(item.get("duration")),
            description=item["description"] if isinstance(item.get("description"), str) else "",
        )
    except (TypeError, ValueError) as exc:
        raise TodoistFetchError(f"todoist task has malformed fields: {exc}") from exc


async def close_task(client: httpx.AsyncClient, token: str, task_id: str) -> None:
    """Complete a task. A recurring task advances to its next date; a normal one is finished."""
    url = f"{TODOIST_TASKS_URL}/{quote(task_id, safe='')}/close"
    try:
        response = await client.post(url, headers={"Authorization": f"Bearer {token}"})
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise TodoistTaskGone("todoist does not know this task") from None
        raise TodoistWriteError(f"todoist close failed: HTTP {exc.response.status_code}") from None
    except httpx.HTTPError as exc:
        # The chained exception text may echo request details, so it is not kept.
        raise TodoistWriteError(f"todoist close failed: {type(exc).__name__}") from None


async def create_task(
    client: httpx.AsyncClient,
    token: str,
    content: str,
    description: str | None = None,
    project_id: str | None = None,
    labels: list[str] | None = None,
    due_date: str | None = None,
    duration_minutes: int | None = None,
) -> str:
    """Create a task (in the inbox unless `project_id` is given) and return its id."""
    payload: dict[str, Any] = {"content": content}
    if duration_minutes:
        payload["duration"] = duration_minutes
        payload["duration_unit"] = "minute"
    if labels:
        payload["labels"] = labels
    if due_date:
        payload["due_date"] = due_date
    if project_id:
        payload["project_id"] = project_id
    if description:
        payload["description"] = description
    try:
        response = await client.post(
            TODOIST_TASKS_URL, headers={"Authorization": f"Bearer {token}"}, json=payload
        )
        response.raise_for_status()
        task_id = response.json().get("id")
    except httpx.HTTPStatusError as exc:
        raise TodoistWriteError(f"todoist create failed: HTTP {exc.response.status_code}") from None
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        # The chained exception text may echo request details, so it is not kept.
        raise TodoistWriteError(f"todoist create failed: {type(exc).__name__}") from None
    if not isinstance(task_id, str) or not task_id:
        raise TodoistWriteError("todoist create failed: no task id in the answer")
    return task_id


async def add_comment(client: httpx.AsyncClient, token: str, task_id: str, content: str) -> str:
    """Add a comment to a task and return the comment id."""
    try:
        response = await client.post(
            TODOIST_COMMENTS_URL,
            headers={"Authorization": f"Bearer {token}"},
            json={"task_id": task_id, "content": content},
        )
        response.raise_for_status()
        comment_id = response.json().get("id")
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise TodoistTaskGone("todoist does not know this task") from None
        raise TodoistWriteError(
            f"todoist comment failed: HTTP {exc.response.status_code}"
        ) from None
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        # The chained exception text may echo request details, so it is not kept.
        raise TodoistWriteError(f"todoist comment failed: {type(exc).__name__}") from None
    if not isinstance(comment_id, str) or not comment_id:
        raise TodoistWriteError("todoist comment failed: no comment id in the answer")
    return comment_id


async def set_labels(
    client: httpx.AsyncClient, token: str, task_id: str, labels: list[str]
) -> None:
    """Replace the label list of a task (Todoist takes the full list, not a delta)."""
    url = f"{TODOIST_TASKS_URL}/{quote(task_id, safe='')}"
    try:
        response = await client.post(
            url, headers={"Authorization": f"Bearer {token}"}, json={"labels": labels}
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise TodoistTaskGone("todoist does not know this task") from None
        raise TodoistWriteError(f"todoist update failed: HTTP {exc.response.status_code}") from None
    except httpx.HTTPError as exc:
        # The chained exception text may echo request details, so it is not kept.
        raise TodoistWriteError(f"todoist update failed: {type(exc).__name__}") from None


async def set_due_date(client: httpx.AsyncClient, token: str, task_id: str, due_date: str) -> None:
    """Move a task to another day (`YYYY-MM-DD`); any time of day on the task is dropped."""
    url = f"{TODOIST_TASKS_URL}/{quote(task_id, safe='')}"
    try:
        response = await client.post(
            url, headers={"Authorization": f"Bearer {token}"}, json={"due_date": due_date}
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise TodoistTaskGone("todoist does not know this task") from None
        raise TodoistWriteError(f"todoist update failed: HTTP {exc.response.status_code}") from None
    except httpx.HTTPError as exc:
        # The chained exception text may echo request details, so it is not kept.
        raise TodoistWriteError(f"todoist update failed: {type(exc).__name__}") from None


HUB_LABEL = "hub"
_HUB_KEY = re.compile(r"^hub-key: (\S+)\s*$", re.MULTILINE)


def hub_key_line(key: str) -> str:
    """The description line that ties a task to an obligation key."""
    return f"hub-key: {key}"


def hub_tasks_by_key(tasks: list[TodoistTask]) -> dict[str, TodoistTask]:
    """Open tasks carrying the `hub` label and a `hub-key:` line, by key (first one wins)."""
    found: dict[str, TodoistTask] = {}
    for task in tasks:
        if HUB_LABEL not in task.labels:
            continue
        match = _HUB_KEY.search(task.description)
        if match:
            found.setdefault(match.group(1), task)
    return found


def _labels(value: object) -> list[str]:
    """Label names from a task; anything that is not a list of strings counts as no labels."""
    if not isinstance(value, list):
        return []
    return [label for label in value if isinstance(label, str)]


def _duration_minutes(value: object) -> int | None:
    """Minutes from a Todoist `duration` object; day units, zero and junk count as none."""
    if not isinstance(value, dict) or value.get("unit") != "minute":
        return None
    amount = value.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        return None
    return amount
