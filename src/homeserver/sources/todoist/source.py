from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

import httpx

from homeserver.sources.base import Record
from homeserver.sources.todoist.client import TIMEOUT_SECONDS, TodoistTask, fetch_active_tasks

SNAPSHOT_KIND = "task_snapshot"


class TodoistSource:
    """Stores the full list of active tasks as one snapshot record per fetch.

    A completed or deleted task simply is not in the next snapshot, so the latest snapshot is
    always the current task list while older snapshots stay as history.
    """

    name = "todoist"

    def __init__(
        self,
        token: str,
        interval_minutes: int,
        max_age_minutes: int,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._token = token
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._now = now

    async def fetch(self) -> list[Record]:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            tasks = await fetch_active_tasks(client, self._token)
        observed_at = self._now()
        return [
            Record(
                source=self.name,
                kind=SNAPSHOT_KIND,
                external_id=observed_at.isoformat(),
                payload={"tasks": [_snapshot(t) for t in tasks]},
                observed_at=observed_at,
            )
        ]


def _snapshot(task: TodoistTask) -> dict[str, Any]:
    """The stored form: the free-text description is not kept, only that there is one."""
    data = asdict(task)
    del data["description"]
    if task.description.strip():
        data["has_description"] = True  # lets the homework desk skip tasks with private notes
    return data
