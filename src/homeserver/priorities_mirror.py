"""Revealed priorities for one calendar month, read from the store (history tables).

Calendar events come from the gcal `event_history` records, completed tasks from recorded
`task_completed` events plus completions derived from snapshot differences (an event wins over a
derived completion of the same task within 10 minutes). Matching and hours are
`priorities.hours_per_area`; this module only gathers the month and words the result.
"""

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from homeserver.core.config import Settings
from homeserver.history import completions_from_snapshots
from homeserver.priorities import (
    AreaHours,
    CompletedTask,
    Rulebook,
    hours_per_area,
    load_rulebook,
)
from homeserver.sources.gcal.client import GcalEvent
from homeserver.sources.todoist.duration import effective_duration
from homeserver.store.repo import Repository

DEDUP_WINDOW = timedelta(minutes=10)


def parse_month(value: str | None, now: datetime, tz: ZoneInfo) -> date:
    """First day of the month named `YYYY-MM`; blank means the previous month at home."""
    if value is None or not value.strip():
        first = now.astimezone(tz).date().replace(day=1)
        return (first - timedelta(days=1)).replace(day=1)
    text = value.strip()
    try:
        if len(text) != 7 or text[4] != "-":
            raise ValueError
        return date(int(text[:4]), int(text[5:]), 1)
    except ValueError:
        raise ValueError("month must look like YYYY-MM") from None


def _hours(value: float) -> str:
    rounded = round(value, 1)
    return f"{rounded:g} h"


def _join(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def mirror_text(month: str, result: AreaHours, rulebook: Rulebook, active_goals: set[int]) -> str:
    """Plain sentences with numbers only: no score, no advice."""
    linked = [
        (area.name, [g for g in area.goal_ids if g in active_goals])
        for area in rulebook.areas
        if not area.private
    ]
    linked = [(name, ids) for name, ids in linked if ids]
    goal_count = len({g for _, ids in linked for g in ids})
    if goal_count:
        noun = "goal" if goal_count == 1 else "goals"
        around = _join([name for name, _ in linked])
        parts = [f"In {month} you set {goal_count} {noun} around {around}."]
    elif active_goals:
        parts = [f"In {month} none of your goals is linked to an area."]
    else:
        parts = [f"In {month} you have no active goals."]
    shares = sorted(result.hours.items(), key=lambda kv: (-kv[1], kv[0]))
    items = [f"{name} {_hours(h)}" for name, h in shares]
    if result.unmapped_hours > 0:
        items.append(f"unmapped {_hours(result.unmapped_hours)}")
    if items:
        parts.append(f"Hours by area: {', '.join(items)}.")
    parts.append(f"{_hours(result.goal_linked_hours)} went to areas linked to your goals.")
    if result.tasks_without_hours:
        n = result.tasks_without_hours
        parts.append(f"{n} completed {'task' if n == 1 else 'tasks'} had no duration.")
    return " ".join(parts)


def _month_bounds(month: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    nxt = (month + timedelta(days=32)).replace(day=1)
    return (
        datetime.combine(month, time.min, tzinfo=tz),
        datetime.combine(nxt, time.min, tzinfo=tz),
    )


def _events(repo: Repository, start: datetime, end: datetime) -> list[GcalEvent]:
    found = []
    for r in repo.list_records_between("gcal", "event_history", start, end):
        p = r.payload
        if "start" not in p:
            continue
        found.append(
            GcalEvent(
                id=str(p.get("id") or ""),
                summary=str(p.get("summary") or ""),
                start=str(p["start"]),
                end=str(p.get("end") or p["start"]),
                all_day=bool(p.get("all_day")),
            )
        )
    return found


def _labels(value: object) -> tuple[str, ...]:
    return tuple(x for x in value if isinstance(x, str)) if isinstance(value, list) else ()


def _tasks(
    repo: Repository, settings: Settings, start: datetime, end: datetime
) -> list[CompletedTask]:
    done: list[tuple[str, datetime, CompletedTask]] = []
    for r in repo.list_records_between("todoist", "task_completed", start, end):
        p = r.payload
        done.append(
            (
                str(p.get("id")),
                r.observed_at,
                CompletedTask(
                    content=str(p.get("content") or ""),
                    labels=_labels(p.get("labels")),
                    duration_minutes=effective_duration(p, settings),
                ),
            )
        )
    seen: dict[str, list[datetime]] = {}
    for task_id, at, _ in done:
        seen.setdefault(task_id, []).append(at)
    snapshots = [
        (r.observed_at, list(r.payload["tasks"]))
        for r in repo.list_records_between(
            "todoist", "task_snapshot", start - timedelta(days=1), end + timedelta(days=1)
        )
    ]
    for c in completions_from_snapshots(snapshots):
        if not start <= c.completed_at < end:
            continue
        if any(abs(c.completed_at - at) <= DEDUP_WINDOW for at in seen.get(c.task_id, [])):
            continue
        minutes = effective_duration(
            {"duration_minutes": c.duration_minutes, "labels": c.labels}, settings
        )
        done.append((c.task_id, c.completed_at, CompletedTask(c.content, tuple(c.labels), minutes)))
    return [t for _, _, t in done]


def _empty(month: str) -> dict[str, Any]:
    return {
        "month": month,
        "enabled": True,
        "has_data": False,
        "text": f"No calendar events or completed tasks are stored for {month}.",
        "hours": {},
        "unmapped_hours": 0.0,
        "goal_linked_hours": 0.0,
        "tasks_without_hours": 0,
    }


def build_priorities_mirror(
    repo: Repository, settings: Settings, rulebook: Rulebook, month: date
) -> dict[str, Any]:
    """The REST body (also used by the MCP tool) for the calendar month starting at `month`."""
    label = f"{month:%Y-%m}"
    tz = ZoneInfo(settings.timezone)
    start, end = _month_bounds(month, tz)
    events = _events(repo, start, end)
    tasks = _tasks(repo, settings, start, end)
    if not events and not tasks:
        return _empty(label)
    result = hours_per_area(events, tasks, rulebook)
    active = {g.id for g in repo.list_goals()}
    return {
        "month": label,
        "enabled": True,
        "has_data": True,
        "text": mirror_text(label, result, rulebook, active),
        "hours": {k: round(v, 2) for k, v in result.hours.items()},
        "unmapped_hours": round(result.unmapped_hours, 2),
        "goal_linked_hours": round(result.goal_linked_hours, 2),
        "tasks_without_hours": result.tasks_without_hours,
    }


def review_mirror_line(
    repo: Repository, settings: Settings, week_start: date, today: date
) -> str | None:
    """'Stated versus lived: ...' for the review whose Sunday is the first Sunday of a month
    (day 1-7): it mirrors the month that just ended. None on other weeks, when the feature is
    off, the rulebook is unusable or the month has no data. Private areas never appear."""
    week_end = week_start + timedelta(days=6)
    if week_end.day > 7 or week_end > today:
        return None
    rulebook = load_rulebook(settings.priorities_file)
    if rulebook is None:
        return None
    month = (week_end.replace(day=1) - timedelta(days=1)).replace(day=1)
    result = build_priorities_mirror(repo, settings, rulebook, month)
    if not result["has_data"]:
        return None
    return f"Stated versus lived: {result['text']}"
