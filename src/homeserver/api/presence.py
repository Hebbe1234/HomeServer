from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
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
