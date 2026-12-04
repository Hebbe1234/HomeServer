from datetime import date, datetime, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import GRAVEYARD_THRESHOLD, get_task_drift, get_tasks, list_events
from homeserver.rhythms import get_overdue_rhythms
from homeserver.sources.commute.windows import parse_windows
from homeserver.store.repo import Repository
from homeserver.week_margin import (
    MarginEvent,
    MarginTask,
    WeekMargin,
    compute_week_margin,
    rank_candidates,
)

router = APIRouter()


class DayOut(BaseModel):
    day: date
    free_minutes: int
    busy_minutes: int


class BlockerOut(BaseModel):
    title: str
    minutes: int
    day: date


class CandidateOut(BaseModel):
    kind: str
    title: str
    reason: str
    day: date | None


class WeekMarginOut(BaseModel):
    """`squeezed` is null (no verdict) with fewer than 4 weeks of calendar history."""

    days: list[DayOut]
    total_minutes: int
    baseline_minutes: int | None
    history_weeks: int
    squeezed: bool | None
    overloaded_day: date | None
    blockers: list[BlockerOut]
    candidates: list[CandidateOut]


def _history(repo: Repository) -> list[MarginEvent]:
    found = []
    for r in repo.list_records("gcal", "event_history"):
        p = r.payload
        if "start" not in p:
            continue
        found.append(
            MarginEvent(
                str(p.get("summary") or ""),
                str(p["start"]),
                str(p["end"]) if p.get("end") else None,
                bool(p.get("all_day")),
            )
        )
    return found


def _candidates(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    margin: WeekMargin,
    events: list[MarginEvent],
    tz: ZoneInfo,
) -> list[CandidateOut]:
    drift = get_task_drift(repo, settings, clock)
    stuck = (
        [
            (t.content, t.postponements)
            for t in drift.tasks
            if t.postponements >= GRAVEYARD_THRESHOLD
        ]
        if drift
        else []
    )
    slipping = [
        (r.title, r.overdue_ratio)
        for r in get_overdue_rhythms(repo, settings, clock)
        if r.source == "calendar"
    ]
    first = margin.days[0].day
    last = first + timedelta(days=len(margin.days))
    week = []
    for ev in events:
        if ev.all_day:
            continue
        day = datetime.fromisoformat(ev.start).astimezone(tz).date()
        if first <= day < last:
            week.append((ev.title, day))
    return [
        CandidateOut(kind=c.kind, title=c.title, reason=c.reason, day=c.day)
        for c in rank_candidates(stuck, slipping, week)
    ]


def build_week_margin(repo: Repository, settings: Settings, clock: Clock) -> dict[str, Any]:
    """The REST body (also used by the MCP tool). Missing calendar, task, graveyard or rhythm
    data gives empty lists, never an error."""
    tz = ZoneInfo(settings.timezone)
    cal = list_events(repo, settings, clock)
    tasks = get_tasks(repo, settings, clock)
    events = [
        MarginEvent(e.summary, e.start, e.end or None, e.all_day)
        for e in (cal.events if cal else [])
    ]
    margin_tasks = [MarginTask(t.content, t.due) for t in (tasks.tasks if tasks else [])]
    margin = compute_week_margin(
        events,
        margin_tasks,
        _history(repo),
        clock.now(),
        parse_windows(settings.commute_windows),
        tz,
    )
    return WeekMarginOut(
        days=[
            DayOut(day=d.day, free_minutes=d.free_minutes, busy_minutes=d.busy_minutes)
            for d in margin.days
        ],
        total_minutes=margin.total_minutes,
        baseline_minutes=margin.baseline_minutes,
        history_weeks=margin.history_weeks,
        squeezed=margin.squeezed,
        overloaded_day=margin.overloaded_day,
        blockers=[BlockerOut(title=b.title, minutes=b.minutes, day=b.day) for b in margin.blockers],
        candidates=_candidates(repo, settings, clock, margin, events, tz),
    ).model_dump(mode="json")


@router.get("/week-margin")
def week_margin(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> WeekMarginOut:
    """Free waking hours (08:00-22:00) per day for the next 7 days, the week total against the
    trailing 8-week median, whether the week is squeezed, what eats the margin and up to 3
    cheapest-to-drop candidates (graveyard tasks, skipped recurring events)."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return WeekMarginOut.model_validate(build_week_margin(repo, settings, clock))
