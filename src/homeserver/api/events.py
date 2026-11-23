from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import list_events
from homeserver.store.repo import Repository

router = APIRouter()


class EventOut(BaseModel):
    id: str
    summary: str
    start: str
    end: str
    all_day: bool


class EventList(BaseModel):
    events: list[EventOut]
    as_of: datetime
    stale: bool


@router.get("/events")
def get_events(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> EventList:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = list_events(repo, settings, clock)
    if result is None:
        raise HTTPException(status_code=404, detail="no event data yet")
    return EventList(
        events=[EventOut(**vars(e)) for e in result.events],
        as_of=result.as_of,
        stale=result.stale,
    )
