import asyncio
from datetime import date, datetime
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import (
    GRAVEYARD_THRESHOLD,
    get_completion_history,
    get_task_drift,
    get_tasks,
)
from homeserver.sources.base import Record
from homeserver.sources.todoist.client import (
    TIMEOUT_SECONDS,
    TodoistTaskGone,
    TodoistWriteError,
    close_task,
)
from homeserver.sources.todoist.source import SNAPSHOT_KIND
from homeserver.store.repo import Repository

COMPLETED_KIND = "task_completed"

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


class DayHistory(BaseModel):
    day: date
    count: int
    by_project: dict[str, int]


@router.get("/tasks/history")
def task_history(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    days: Annotated[int, Query(ge=1, le=365)] = 30,
) -> list[DayHistory]:
    """Completed tasks per local day, newest first; counts and project ids only."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return [DayHistory(**vars(d)) for d in get_completion_history(repo, settings, clock, days)]


class GraveyardTask(BaseModel):
    id: str
    content: str
    due: str | None
    project_id: str
    labels: list[str]
    first_seen: datetime
    postponements: int


class RateOut(BaseModel):
    key: str
    tasks: int
    postponements: int
    rate: float


class Graveyard(BaseModel):
    tasks: list[GraveyardTask]
    by_project: list[RateOut]
    by_label: list[RateOut]
    threshold: int
    as_of: datetime
    stale: bool


def graveyard_body(result: Any, limit: int) -> Graveyard:
    stuck = [t for t in result.tasks if t.postponements >= GRAVEYARD_THRESHOLD]
    return Graveyard(
        tasks=[GraveyardTask(**vars(t)) for t in stuck[:limit]],
        by_project=[RateOut(**vars(r)) for r in result.by_project],
        by_label=[RateOut(**vars(r)) for r in result.by_label],
        threshold=GRAVEYARD_THRESHOLD,
        as_of=result.as_of,
        stale=result.stale,
    )


@router.get("/tasks/graveyard")
def task_graveyard(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    limit: Annotated[int, Query(ge=1, le=100)] = 5,
) -> Graveyard:
    """Active, non-recurring tasks postponed 3+ times (most first), plus reschedule rates."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_task_drift(repo, settings, clock)
    if result is None:
        raise HTTPException(status_code=404, detail="no task data yet")
    return graveyard_body(result, limit)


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


def _record_and_drop(repo: Repository, task_id: str, now: datetime) -> None:
    """Record the completion before the task leaves the snapshot; both commit together."""
    _record_completion(repo, task_id, now)
    _drop_from_snapshot(repo, task_id)
    repo.session.commit()


def _record_completion(repo: Repository, task_id: str, now: datetime) -> None:
    """Store a task_completed event; fields come from the latest snapshot when it holds the task."""
    payload: dict[str, Any] = {"id": task_id}
    latest = repo.latest_record("todoist", SNAPSHOT_KIND)
    tasks = latest.payload["tasks"] if latest else []
    task = next((t for t in tasks if t["id"] == task_id), None)
    if task is not None:
        payload |= {
            "content": task.get("content"),
            "project_id": task.get("project_id"),
            "labels": task.get("labels", []),
        }
    repo.upsert_record(
        Record("todoist", COMPLETED_KIND, f"{task_id}@{now.isoformat()}", payload, now)
    )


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
    await asyncio.to_thread(_record_and_drop, repo, task_id, clock.now())
    return Completed(id=task_id, completed=True)
