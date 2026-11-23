from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_tasks
from homeserver.store.repo import Repository

router = APIRouter()


class TaskOut(BaseModel):
    id: str
    content: str
    due: str | None
    priority: int
    project_id: str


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
