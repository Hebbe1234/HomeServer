import asyncio
from datetime import datetime
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_tasks
from homeserver.sources.base import Record
from homeserver.sources.todoist.client import (
    TIMEOUT_SECONDS,
    TodoistTaskGone,
    TodoistWriteError,
    close_task,
)
from homeserver.sources.todoist.source import SNAPSHOT_KIND
from homeserver.store.repo import Repository

router = APIRouter()


class TaskOut(BaseModel):
    id: str
    content: str
    due: str | None
    priority: int
    project_id: str
    labels: list[str]


class TaskList(BaseModel):
    tasks: list[TaskOut]
    as_of: datetime
    stale: bool


@router.get("/tasks")
def list_tasks(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> TaskList:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_tasks(repo, settings, clock)
    if result is None:
        raise HTTPException(status_code=404, detail="no task data yet")
    return TaskList(
        tasks=[TaskOut(**vars(t)) for t in result.tasks],
        as_of=result.as_of,
        stale=result.stale,
    )


class Completed(BaseModel):
    id: str
    completed: bool


def _drop_from_snapshot(repo: Repository, task_id: str) -> None:
    """Remove the task from the latest stored snapshot, keeping the snapshot's own age."""
    latest = repo.latest_record("todoist", SNAPSHOT_KIND)
    if latest is None:
        return
    kept = [t for t in latest.payload["tasks"] if t["id"] != task_id]
    repo.upsert_record(
        Record(latest.source, latest.kind, latest.external_id, {"tasks": kept}, latest.observed_at)
    )
    repo.session.commit()


@router.post("/tasks/{task_id}/complete")
async def complete_task(
    task_id: str, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Completed:
    """Complete a task in Todoist and drop it from the stored list right away.

    A recurring task advances to its next date in Todoist and shows up again after the next
    sync. A task the hub does not hold is a 404 (also the answer to a second tap).
    """
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    if settings.todoist_token is None:
        raise HTTPException(status_code=503, detail="todoist is not configured")
    current = await asyncio.to_thread(get_tasks, repo, settings, clock)
    if current is None or not any(t.id == task_id for t in current.tasks):
        raise HTTPException(status_code=404, detail="unknown task")
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            await close_task(client, settings.todoist_token.get_secret_value(), task_id)
    except TodoistTaskGone:
        pass  # completed elsewhere in the meantime: the goal is reached, tidy up our copy
    except TodoistWriteError:
        raise HTTPException(status_code=502, detail="todoist request failed") from None
    await asyncio.to_thread(_drop_from_snapshot, repo, task_id)
    return Completed(id=task_id, completed=True)
