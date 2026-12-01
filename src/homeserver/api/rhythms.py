from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.rhythms import Rhythm, get_overdue_rhythms, rhythm_notes
from homeserver.store.repo import Repository

router = APIRouter()


class RhythmOut(BaseModel):
    title: str
    typical_days: float
    last_seen: date
    overdue_ratio: float
    source: Literal["calendar", "todoist"]
    key: str


class OverdueRhythms(BaseModel):
    rhythms: list[RhythmOut]
    notes: list[str] = []


def overdue_body(
    rhythms: list[Rhythm], limit: int, notes: list[str] | None = None
) -> OverdueRhythms:
    return OverdueRhythms(
        rhythms=[RhythmOut(**vars(r)) for r in rhythms[:limit]], notes=notes or []
    )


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
    return overdue_body(
        get_overdue_rhythms(repo, settings, clock), limit, rhythm_notes(repo, settings, clock)
    )


@router.post("/rhythms/{key}/mute", status_code=204)
def mute_rhythm(
    key: str, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    """Hide a rhythm (by its `key`) from the Day screen, the review and the overdue list."""
    clock: Clock = request.app.state.clock
    try:
        repo.mute_rhythm(key, clock.now())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return Response(status_code=204)


@router.delete("/rhythms/{key}/mute", status_code=204)
def unmute_rhythm(key: str, repo: Annotated[Repository, Depends(get_repo)]) -> Response:
    """Show a muted rhythm again; unmuting one that is not muted is fine."""
    repo.unmute_rhythm(key)
    return Response(status_code=204)
