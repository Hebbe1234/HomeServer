import datetime as dt
from collections.abc import Iterator
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.repo import Repository
from homeserver.welfare import WelfareStatus, record_im_fine, set_away_until, welfare_status

router = APIRouter()

MAX_AWAY_DAYS = 90


class WelfareStatusOut(BaseModel):
    enabled: bool
    state: str  # ok, nudge or alert; always ok when disabled
    since: dt.datetime | None
    hours_since_last_sign: float | None
    last_signal: str | None
    snooze_until: dt.datetime | None

    @classmethod
    def from_status(cls, s: WelfareStatus) -> "WelfareStatusOut":
        return cls(
            enabled=s.enabled,
            state=s.level,
            since=s.since,
            hours_since_last_sign=s.hours_since_last_sign,
            last_signal=s.last_signal,
            snooze_until=s.snooze_until,
        )


class AwayIn(BaseModel):
    until: dt.date


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


def _status(request: Request, repo: Repository) -> WelfareStatusOut:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return WelfareStatusOut.from_status(welfare_status(repo, settings, clock.now()))


@router.get("/welfare/status")
def get_status(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> WelfareStatusOut:
    return _status(request, repo)


@router.post("/welfare/ok")
def post_ok(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> WelfareStatusOut:
    """ "I'm fine": records a sign of life and resets the episode to `ok`."""
    clock: Clock = request.app.state.clock
    record_im_fine(repo, clock.now())
    repo.session.commit()
    return _status(request, repo)


@router.post("/welfare/away")
def post_away(
    body: AwayIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> WelfareStatusOut:
    """Snooze the watch until the start of `until` (local time zone); silence counts from then."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    now = clock.now()
    tz = ZoneInfo(settings.timezone)
    today = now.astimezone(tz).date()
    if body.until <= today:
        raise HTTPException(status_code=422, detail="until must be a future date")
    if body.until > today + dt.timedelta(days=MAX_AWAY_DAYS):
        raise HTTPException(status_code=422, detail=f"until is at most {MAX_AWAY_DAYS} days away")
    until = dt.datetime.combine(body.until, dt.time(), tzinfo=tz)
    set_away_until(repo, now, until)
    repo.session.commit()
    return _status(request, repo)
