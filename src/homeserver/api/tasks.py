import asyncio
from datetime import date, datetime
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, field_validator

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import (
    GRAVEYARD_THRESHOLD,
    get_completion_history,
    get_task_drift,
    get_tasks,
    get_triage,
)
from homeserver.sources.base import Record
from homeserver.sources.todoist.client import (
    TIMEOUT_SECONDS,
    TodoistTaskGone,
    TodoistWriteError,
    close_task,
    create_task,
    set_due_date,
    set_labels,
)
from homeserver.sources.todoist.source import SNAPSHOT_KIND
from homeserver.store.repo import Repository

COMPLETED_KIND = "task_completed"
TRIAGE_ACTION_KIND = "triage_action"
TRIAGE_SOURCE = "triage"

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


class TriageTaskOut(BaseModel):
    id: str
    content: str
    due: str | None
    priority: int
    project_id: str
    labels: list[str]
    suggested: date
    postponements: int = 0  # times the due day moved later; 0 when unknown


class DayLoadOut(BaseModel):
    day: date
    event_hours: float
    task_count: int


class ShortcutsOut(BaseModel):
    tomorrow: date
    weekend: date
    next_week: date


class FixedItemOut(BaseModel):
    summary: str
    start: str


class Triage(BaseModel):
    tasks: list[TriageTaskOut]
    load: list[DayLoadOut]
    shortcuts: ShortcutsOut
    as_of: datetime
    stale: bool
    trigger_time: str
    tomorrow_first: FixedItemOut | None


def postponement_map(repo: Repository, settings: Settings, clock: Clock) -> dict[str, int]:
    """Task id to how often its due day moved later (recurring and hidden tasks are absent)."""
    drift = get_task_drift(repo, settings, clock)
    return {t.id: t.postponements for t in drift.tasks} if drift else {}


# Declared before any /tasks/{task_id} route so the literal path is never read as an id.
@router.get("/tasks/triage")
def task_triage(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> Triage:
    """Overdue and due-today tasks with per-day load for the next 7 days and a suggested day."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_triage(repo, settings, clock)
    if result is None:
        raise HTTPException(status_code=404, detail="no task data yet")
    moves = postponement_map(repo, settings, clock)
    return Triage(
        tasks=[TriageTaskOut(**vars(t), postponements=moves.get(t.id, 0)) for t in result.tasks],
        load=[DayLoadOut(**vars(d)) for d in result.load],
        shortcuts=ShortcutsOut(**vars(result.shortcuts)),
        as_of=result.as_of,
        stale=result.stale,
        trigger_time=result.trigger_time,
        tomorrow_first=FixedItemOut(**vars(result.tomorrow_first))
        if result.tomorrow_first
        else None,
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
        if task.get("duration_minutes") is not None:
            payload["duration_minutes"] = task["duration_minutes"]
    repo.upsert_record(
        Record("todoist", COMPLETED_KIND, f"{task_id}@{now.isoformat()}", payload, now)
    )


def _log_triage_action(
    repo: Repository, task_id: str, action: str, now: datetime, from_due: str | None, to: str | None
) -> None:
    """Store one triage_action event (the caller commits)."""
    payload = {"task_id": task_id, "action": action, "from": from_due, "to": to}
    repo.upsert_record(
        Record(
            "todoist",
            TRIAGE_ACTION_KIND,
            f"{task_id}@{now.isoformat()}@{action}@{to}",
            payload,
            now,
        )
    )


def _log_and_commit(
    repo: Repository, task_id: str, action: str, now: datetime, from_due: str | None, to: str | None
) -> None:
    _log_triage_action(repo, task_id, action, now, from_due, to)
    repo.session.commit()


class Buried(BaseModel):
    id: str
    buried: bool


def _add_label_to_snapshot(repo: Repository, task_id: str, label: str) -> None:
    _add_labels_to_snapshot(repo, task_id, [label])


def _add_labels_to_snapshot(repo: Repository, task_id: str, labels: list[str]) -> None:
    """Add the labels to the task in the latest snapshot, keeping the snapshot's own age."""
    latest = repo.latest_record("todoist", SNAPSHOT_KIND)
    if latest is None:
        return
    tasks = [
        {**t, "labels": [*t.get("labels", []), *labels]} if t["id"] == task_id else t
        for t in latest.payload["tasks"]
    ]
    repo.upsert_record(
        Record(latest.source, latest.kind, latest.external_id, {"tasks": tasks}, latest.observed_at)
    )
    repo.session.commit()


@router.post("/tasks/{task_id}/bury")
async def bury_task(
    task_id: str,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    source: str | None = None,
) -> Buried:
    """Hide a task by adding the hidden label (default "gemt") to it in Todoist.

    The task keeps its other labels, stays open in Todoist and disappears from the screens and
    the graveyard. Burying twice is harmless. A task the hub does not hold is a 404.
    """
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    label = settings.todoist_hidden_label
    if settings.todoist_token is None or not label:
        raise HTTPException(status_code=503, detail="burying is not configured")
    current = await asyncio.to_thread(get_tasks, repo, settings, clock)
    task = next((t for t in current.tasks if t.id == task_id), None) if current else None
    if task is None:
        raise HTTPException(status_code=404, detail="unknown task")
    if any(x.casefold() == label.casefold() for x in task.labels):
        return Buried(id=task_id, buried=True)
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            await set_labels(
                client, settings.todoist_token.get_secret_value(), task_id, [*task.labels, label]
            )
    except TodoistTaskGone:
        raise HTTPException(status_code=404, detail="unknown task") from None
    except TodoistWriteError:
        raise HTTPException(status_code=502, detail="todoist request failed") from None
    await asyncio.to_thread(_add_label_to_snapshot, repo, task_id, label)
    if source == TRIAGE_SOURCE:
        await asyncio.to_thread(_log_and_commit, repo, task_id, "bury", clock.now(), task.due, None)
    return Buried(id=task_id, buried=True)


@router.post("/tasks/{task_id}/complete")
async def complete_task(
    task_id: str,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    source: str | None = None,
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
    task = next((t for t in current.tasks if t.id == task_id), None) if current else None
    if task is None:
        raise HTTPException(status_code=404, detail="unknown task")
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            await close_task(client, settings.todoist_token.get_secret_value(), task_id)
    except TodoistTaskGone:
        pass  # completed elsewhere in the meantime: the goal is reached, tidy up our copy
    except TodoistWriteError:
        raise HTTPException(status_code=502, detail="todoist request failed") from None
    await asyncio.to_thread(_record_and_drop, repo, task_id, clock.now())
    if source == TRIAGE_SOURCE:
        await asyncio.to_thread(
            _log_and_commit, repo, task_id, "complete", clock.now(), task.due, None
        )
    return Completed(id=task_id, completed=True)


class RescheduleIn(BaseModel):
    due: str

    @field_validator("due")
    @classmethod
    def _plain_date(cls, value: str) -> str:
        if len(value) != 10:
            raise ValueError("due must be a date as YYYY-MM-DD")
        try:
            date.fromisoformat(value)
        except ValueError:
            raise ValueError("due must be a date as YYYY-MM-DD") from None
        return value


class Rescheduled(BaseModel):
    id: str
    due: str
    previous_due: str | None  # the day part only; send it back to undo


def _set_due_in_snapshot(repo: Repository, task_id: str, due: str) -> None:
    """Set the task's due date in the latest snapshot, keeping the snapshot's own age."""
    latest = repo.latest_record("todoist", SNAPSHOT_KIND)
    if latest is None:
        return
    tasks = [{**t, "due": due} if t["id"] == task_id else t for t in latest.payload["tasks"]]
    repo.upsert_record(
        Record(latest.source, latest.kind, latest.external_id, {"tasks": tasks}, latest.observed_at)
    )


def _store_reschedule(
    repo: Repository, task_id: str, now: datetime, previous: str | None, due: str
) -> None:
    _set_due_in_snapshot(repo, task_id, due)
    _log_triage_action(repo, task_id, "reschedule", now, previous, due)
    repo.session.commit()


@router.post("/tasks/{task_id}/reschedule")
async def reschedule_task(
    task_id: str,
    body: RescheduleIn,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
) -> Rescheduled:
    """Move a task to another day in Todoist and in the stored list, and log the triage action.

    Undo is this same call with `previous_due` from the response. A recurring task is refused
    with 409: sending a plain date would replace its recurrence rule.
    """
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    if settings.todoist_token is None:
        raise HTTPException(status_code=503, detail="todoist is not configured")
    latest = await asyncio.to_thread(repo.latest_record, "todoist", SNAPSHOT_KIND)
    task = (
        next((t for t in latest.payload["tasks"] if t["id"] == task_id), None) if latest else None
    )
    if task is None:
        raise HTTPException(status_code=404, detail="unknown task")
    if task.get("recurring"):
        raise HTTPException(
            status_code=409,
            detail="recurring tasks cannot be rescheduled without losing the repeat",
        )
    previous = task.get("due")
    previous_day = previous[:10] if isinstance(previous, str) else None
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            await set_due_date(client, settings.todoist_token.get_secret_value(), task_id, body.due)
    except TodoistTaskGone:
        raise HTTPException(status_code=404, detail="unknown task") from None
    except TodoistWriteError:
        raise HTTPException(status_code=502, detail="todoist request failed") from None
    await asyncio.to_thread(_store_reschedule, repo, task_id, clock.now(), previous_day, body.due)
    return Rescheduled(id=task_id, due=body.due, previous_due=previous_day)


STEP_PREFIX = "Første skridt: "
STEP_LABEL = "lille-skridt"
STEP_MINUTES = 10


def first_step_content(content: str) -> str:
    """Title of the small first-step task made from `content` (an existing prefix is kept once)."""
    text = content.strip()
    return text if text.startswith(STEP_PREFIX) else f"{STEP_PREFIX}{text}"


class StopIn(BaseModel):
    action: Literal["shrink", "drop", "wait", "anyway"]


class Stopped(BaseModel):
    id: str
    action: str
    new_task_id: str | None  # shrink only: the first-step task


@router.post("/tasks/{task_id}/stop")
async def stop_task(
    task_id: str,
    body: StopIn,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
) -> Stopped:
    """Answer the third-time stop on a task that keeps being postponed.

    `shrink` makes a 10 minute "Første skridt" task for today in the same project, `drop` hides
    the task like /bury, `wait` adds the waiting label ("venter") and hides it too, `anyway`
    changes nothing in Todoist. Every answer is logged as a triage action. A recurring task is
    refused with 409, an unknown one is a 404.
    """
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    if settings.todoist_token is None:
        raise HTTPException(status_code=503, detail="todoist is not configured")
    latest = await asyncio.to_thread(repo.latest_record, "todoist", SNAPSHOT_KIND)
    task = (
        next((t for t in latest.payload["tasks"] if t["id"] == task_id), None) if latest else None
    )
    if task is None:
        raise HTTPException(status_code=404, detail="unknown task")
    if task.get("recurring"):
        raise HTTPException(
            status_code=409, detail="recurring tasks cannot be stopped: they repeat anyway"
        )
    token = settings.todoist_token.get_secret_value()
    labels: list[str] = list(task.get("labels", []))
    now = clock.now()
    new_task_id: str | None = None
    logged = "move_anyway" if body.action == "anyway" else body.action
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            if body.action == "shrink":
                today = now.astimezone(ZoneInfo(settings.timezone)).date().isoformat()
                new_task_id = await create_task(
                    client,
                    token,
                    first_step_content(task["content"]),
                    project_id=task["project_id"],
                    labels=[STEP_LABEL],
                    due_date=today,
                    duration_minutes=STEP_MINUTES,
                )
            elif body.action in ("drop", "wait"):
                wanted = [settings.todoist_hidden_label]
                if body.action == "wait":
                    wanted.insert(0, settings.todoist_waiting_label)
                if not all(wanted):
                    raise HTTPException(status_code=503, detail=f"{body.action} is not configured")
                have = {x.casefold() for x in labels}
                missing = [x for x in wanted if x.casefold() not in have]
                if missing:
                    await set_labels(client, token, task_id, [*labels, *missing])
                    await asyncio.to_thread(_add_labels_to_snapshot, repo, task_id, missing)
    except TodoistTaskGone:
        raise HTTPException(status_code=404, detail="unknown task") from None
    except TodoistWriteError:
        raise HTTPException(status_code=502, detail="todoist request failed") from None
    due = task.get("due")
    await asyncio.to_thread(
        _log_and_commit,
        repo,
        task_id,
        logged,
        now,
        due[:10] if isinstance(due, str) else None,
        None,
    )
    return Stopped(id=task_id, action=body.action, new_task_id=new_task_id)
