import threading
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.rhythms import Rhythm, get_overdue_rhythms, rhythm_notes
from homeserver.store.repo import Repository

router = APIRouter()

Overdue = tuple[list[Rhythm], list[str]]


class OverdueCache:
    """The overdue list and its notes, kept for a few minutes per local day.

    Computing them replays the whole task history (about a second), while the answer only
    changes when new data arrives or a rhythm is muted, so a short TTL is plenty.
    """

    TTL = timedelta(minutes=5)

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entry: tuple[date, datetime, Overdue] | None = None

    def get(self, now: datetime, day: date, compute: Callable[[], Overdue]) -> Overdue:
        with self._lock:
            entry = self._entry
        if entry is not None and entry[0] == day and now - entry[1] < self.TTL:
            return entry[2]
        value = compute()
        with self._lock:
            self._entry = (day, now, value)
        return value

    def clear(self) -> None:
        with self._lock:
            self._entry = None


def _cache(request: Request) -> OverdueCache:
    cache: OverdueCache | None = getattr(request.app.state, "overdue_cache", None)
    if cache is None:
        cache = request.app.state.overdue_cache = OverdueCache()
    return cache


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
    now = clock.now()
    day = now.astimezone(ZoneInfo(settings.timezone)).date()
    found, notes = _cache(request).get(
        now,
        day,
        lambda: (
            get_overdue_rhythms(repo, settings, clock),
            rhythm_notes(repo, settings, clock),
        ),
    )
    return overdue_body(found, limit, notes)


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
    _cache(request).clear()
    return Response(status_code=204)


@router.delete("/rhythms/{key}/mute", status_code=204)
def unmute_rhythm(
    key: str, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    """Show a muted rhythm again; unmuting one that is not muted is fine."""
    repo.unmute_rhythm(key)
    _cache(request).clear()
    return Response(status_code=204)
