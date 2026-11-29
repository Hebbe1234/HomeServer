from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.fresh_air import FreshAirResult, get_fresh_air
from homeserver.presence import IndoorStreak, get_indoor_streak
from homeserver.store.repo import Repository

router = APIRouter()


class IndoorStreakOut(BaseModel):
    """Days since the owner last left home for 30+ minutes. Never carries MACs or device names."""

    status: Literal["ok", "unknown"]
    streak_days: int | None = None
    last_away_end: datetime | None = None
    longest_streak_days: int | None = None
    days_out: int | None = None
    days_observed: int | None = None
    period_days: int | None = None

    @classmethod
    def from_streak(cls, s: IndoorStreak) -> "IndoorStreakOut":
        return cls(**vars(s))


@router.get("/presence/streak")
def presence_streak(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    days: Annotated[int, Query(ge=1, le=366, description="Period for the longest streak")] = 30,
) -> IndoorStreakOut:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return IndoorStreakOut.from_streak(get_indoor_streak(repo, settings, clock, days))


class FreshAirOut(BaseModel):
    """The indoor streak and, when it is worth going out, one suggested slot (one quiet line)."""

    streak_days: int | None = None
    text: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None

    @classmethod
    def from_result(cls, r: FreshAirResult) -> "FreshAirOut":
        s = r.suggestion
        if s is None:
            return cls(streak_days=r.streak_days)
        return cls(
            streak_days=r.streak_days,
            text=s.text,
            starts_at=s.slot.starts_at,
            ends_at=s.slot.ends_at,
        )


@router.get("/presence/fresh-air")
def presence_fresh_air(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> FreshAirOut:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return FreshAirOut.from_result(get_fresh_air(repo, settings, clock))
