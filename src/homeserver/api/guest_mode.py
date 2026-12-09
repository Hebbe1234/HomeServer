from datetime import datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.guest_mode import (
    GuestStatus,
    ManualGuest,
    current_status,
    default_until,
    save_manual,
)
from homeserver.store.repo import Repository

router = APIRouter()


class GuestOut(BaseModel):
    active: bool
    reason: Literal["manual", "calendar"] | None
    until: datetime | None

    @classmethod
    def from_status(cls, s: GuestStatus) -> "GuestOut":
        return cls(active=s.active, reason=s.reason, until=s.until)


class GuestIn(BaseModel):
    on: bool


@router.get("/guest-mode")
def read_guest_mode(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> GuestOut:
    """Whether the screens should hide private cards, and why."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return GuestOut.from_status(current_status(repo, settings, clock.now()))


@router.post("/guest-mode")
def set_guest_mode(
    body: GuestIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> GuestOut:
    """Switch guest mode on or off by hand until 04:00 local the next morning."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    now = clock.now()
    until = default_until(now, ZoneInfo(settings.timezone))
    save_manual(repo, ManualGuest(body.on, until), now)
    repo.session.commit()
    return GuestOut.from_status(current_status(repo, settings, now))
