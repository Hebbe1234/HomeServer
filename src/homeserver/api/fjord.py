from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.fjord import Basis, FjordResult, MonthStats, Status, get_fjord
from homeserver.store.repo import Repository

router = APIRouter()


class FjordMonthOut(BaseModel):
    month: str
    high_cm: float | None
    low_cm: float | None
    mean_water_temperature_c: float | None

    @classmethod
    def from_stats(cls, m: MonthStats) -> "FjordMonthOut":
        return cls(**vars(m))


class FjordOut(BaseModel):
    """Water level at Alborg Ost (DMI tide gauge), whether it is unusual, and the month so far."""

    status: Status
    observed_at: datetime | None = None
    level_cm: float | None = None
    unusual: bool = False
    basis: Basis | None = None
    threshold_cm: float | None = None
    water_temperature_c: float | None = None
    month: FjordMonthOut | None = None
    line: str | None = None

    @classmethod
    def from_result(cls, r: FjordResult) -> "FjordOut":
        return cls(
            status=r.status,
            observed_at=r.observed_at,
            level_cm=r.level_cm,
            unusual=r.unusual,
            basis=r.basis,
            threshold_cm=r.threshold_cm,
            water_temperature_c=r.water_temperature_c,
            month=FjordMonthOut.from_stats(r.month) if r.month else None,
            line=r.line,
        )


def build_fjord(repo: Repository, settings: Settings, clock: Clock) -> FjordOut:
    return FjordOut.from_result(get_fjord(repo, settings, clock))


@router.get("/fjord")
def fjord(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> FjordOut:
    """The latest fjord level, whether it is unusual, and this month's high, low and temperature."""
    return build_fjord(repo, request.app.state.settings, request.app.state.clock)
