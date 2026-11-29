from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.rhythms import Rhythm, get_overdue_rhythms
from homeserver.store.repo import Repository

router = APIRouter()


class RhythmOut(BaseModel):
    title: str
    typical_days: float
    last_seen: date
    overdue_ratio: float
    source: Literal["calendar", "todoist"]


class OverdueRhythms(BaseModel):
    rhythms: list[RhythmOut]


def overdue_body(rhythms: list[Rhythm], limit: int) -> OverdueRhythms:
    return OverdueRhythms(rhythms=[RhythmOut(**vars(r)) for r in rhythms[:limit]])


@router.get("/rhythms/overdue")
def overdue_rhythms(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
) -> OverdueRhythms:
    """Things you do at a steady interval whose last occurrence is more than 1.3 intervals ago
    (also rhythms that quietly stopped), most overdue first."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return overdue_body(get_overdue_rhythms(repo, settings, clock), limit)
