from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.meter_loader import MeterReport, get_meter
from homeserver.store.repo import Repository

router = APIRouter()


class DayKwhOut(BaseModel):
    day: date
    kwh: float


class BaselineOut(BaseModel):
    label: str
    month_dkk: float


class MeterOut(BaseModel):
    status: str  # "ok" or "insufficient_data"
    reason: str | None = None
    data_to: date | None = None
    fit_r2: float | None = None
    weak_fit: bool | None = None
    tariff_included: bool | None = None
    base_kwh_per_day: float | None = None
    slope_kwh_per_degree: float | None = None
    month_to_date_kwh: float | None = None
    month_to_date_dkk: float | None = None
    forecast_month_dkk: float | None = None
    low_dkk: float | None = None
    high_dkk: float | None = None
    next7_kwh: list[DayKwhOut] | None = None
    cold_adds_dkk: float | None = None
    baseline: BaselineOut | None = None
    line: str | None = None  # the Day-screen line; None when it should stay hidden

    @classmethod
    def from_report(cls, report: MeterReport) -> "MeterOut":
        f = report.forecast
        return cls(
            status=f.status,
            reason=f.reason,
            data_to=f.data_to,
            fit_r2=f.fit_r2,
            weak_fit=f.weak_fit,
            tariff_included=f.tariff_included,
            base_kwh_per_day=f.base_kwh_per_day,
            slope_kwh_per_degree=f.slope_kwh_per_degree,
            month_to_date_kwh=f.month_to_date_kwh,
            month_to_date_dkk=f.month_to_date_dkk,
            forecast_month_dkk=f.forecast_month_dkk,
            low_dkk=f.low_dkk,
            high_dkk=f.high_dkk,
            next7_kwh=(
                None if f.next7_kwh is None else [DayKwhOut(day=d, kwh=k) for d, k in f.next7_kwh]
            ),
            cold_adds_dkk=f.cold_adds_dkk,
            baseline=(
                None
                if report.baseline is None
                else BaselineOut(label=report.baseline.label, month_dkk=report.baseline.month_dkk)
            ),
            line=report.line,
        )


def build_meter(repo: Repository, settings: Settings, clock: Clock) -> MeterOut:
    return MeterOut.from_report(get_meter(repo, settings, clock))


@router.get("/meter")
def meter(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> MeterOut:
    """Electricity bill forecast for this month from smart-meter days against temperature."""
    clock: Clock = request.app.state.clock
    settings: Settings = request.app.state.settings
    return build_meter(repo, settings, clock)
