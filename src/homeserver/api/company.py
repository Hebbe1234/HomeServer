import logging
from datetime import date, timedelta
from statistics import median
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select

from homeserver.api.weather import get_repo
from homeserver.api.week_margin import build_week_margin
from homeserver.company_job import (
    WINDOW_WEEKS,
    WeekTotals,
    compute_days,
    has_network_history,
    rollup,
    week_start_of,
)
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.models import CompanyWeekRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)
router = APIRouter()

MIN_EVENING_FREE_MINUTES = 60


class WeekOut(BaseModel):
    week_start: date
    evenings_with_company: int
    shared_meals: int
    visit_hours: float
    guest_devices: int


class CompanyOut(BaseModel):
    """`status` is "unknown" without any Wi-Fi presence history; counts are then empty."""

    status: Literal["ok", "unknown"]
    current_week: WeekOut | None = None
    median_evenings: float | None = None  # 8-week median of evenings with company
    history_weeks: int = 0
    empty_evenings: list[date] = []  # rest of this week with no company yet and room in it


def _out(t: WeekTotals) -> WeekOut:
    return WeekOut(
        week_start=t.week_start,
        evenings_with_company=t.evenings_with_company,
        shared_meals=t.shared_meals,
        visit_hours=t.visit_hours,
        guest_devices=t.guest_devices,
    )


def _empty_evenings(
    repo: Repository, settings: Settings, clock: Clock, today: date, taken: set[date]
) -> list[date]:
    week_end = week_start_of(today) + timedelta(days=6)
    try:
        margin = build_week_margin(repo, settings, clock)
        free = {
            date.fromisoformat(d["day"]): int(d["free_minutes"])
            for d in margin["days"]
            if date.fromisoformat(d["day"]) <= week_end
        }
    except Exception:  # the margin is a refinement only
        logger.exception("week margin unavailable for the company ledger")
        free = {}
    rest = [today + timedelta(days=i) for i in range(1, (week_end - today).days + 1)]
    return [
        d
        for d in rest
        if d not in taken and free.get(d, MIN_EVENING_FREE_MINUTES) >= MIN_EVENING_FREE_MINUTES
    ]


def build_company(repo: Repository, settings: Settings, clock: Clock) -> CompanyOut:
    """The /company payload; the MCP tool serves the same."""
    if not has_network_history(repo):
        return CompanyOut(status="unknown")
    now = clock.now()
    today = now.astimezone(ZoneInfo(settings.timezone)).date()
    this_week = week_start_of(today)
    days = [d for d in compute_days(repo, settings, now) if week_start_of(d.day) == this_week]
    current = next(iter(rollup(days)), WeekTotals(this_week, 0, 0, 0.0, 0))
    rows = repo.session.scalars(
        select(CompanyWeekRow)
        .where(CompanyWeekRow.week_start < this_week)
        .order_by(CompanyWeekRow.week_start.desc())
        .limit(WINDOW_WEEKS)
    ).all()
    taken = {d.day for d in days if d.evenings_with_company}
    return CompanyOut(
        status="ok",
        current_week=_out(current),
        median_evenings=float(median(r.evenings_with_company for r in rows)) if rows else None,
        history_weeks=len(rows),
        empty_evenings=_empty_evenings(repo, settings, clock, today, taken),
    )


def company_body(repo: Repository, settings: Settings, clock: Clock) -> dict[str, Any]:
    return build_company(repo, settings, clock).model_dump(mode="json")


@router.get("/company")
def get_company(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> CompanyOut:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return build_company(repo, settings, clock)
