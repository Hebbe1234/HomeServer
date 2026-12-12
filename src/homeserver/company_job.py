"""Company ledger job: recompute the last 8 weeks from Wi-Fi presence and calendar events.

Visit-level rows (`company_day`, guest devices as salted hashes only) are replaced for the window
and pruned after 90 days; the weekly rollup (`company_week`, counts and hours) is upserted, so a
second run changes nothing. Without network history nothing is written.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from homeserver.company import (
    CompanyDay,
    MealEvent,
    dedupe,
    online_intervals,
    shared_meals,
    visits,
)
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.presence import PresenceChange
from homeserver.store.db import OpenRepo
from homeserver.store.models import CompanyDayRow, CompanyWeekRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

WINDOW_WEEKS = 8
RETENTION_DAYS = 90
_LOOKBACK_MARGIN = timedelta(days=2)
_FALLBACK_SECRET = "homeserver-company-ledger"  # noqa: S105 - a salt label, not a credential


@dataclass(frozen=True)
class WeekTotals:
    week_start: date
    evenings_with_company: int
    shared_meals: int
    visit_hours: float
    guest_devices: int


def week_start_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def window_start(today: date) -> date:
    """Monday of the week that is 7 weeks before the current one (8 weeks incl. this one)."""
    return week_start_of(today) - timedelta(weeks=WINDOW_WEEKS - 1)


def rollup(days: list[CompanyDay]) -> list[WeekTotals]:
    """Weekly totals (Monday keyed) of per-day ledger entries; guests are distinct hashes."""
    by_week: dict[date, list[CompanyDay]] = {}
    for d in days:
        by_week.setdefault(week_start_of(d.day), []).append(d)
    return [
        WeekTotals(
            week,
            sum(1 for d in ds if d.evenings_with_company),
            sum(d.shared_meals for d in ds),
            round(sum(d.visit_minutes for d in ds) / 60, 2),
            len({h for d in ds for h in d.guest_hashes}),
        )
        for week, ds in sorted(by_week.items())
    ]


def _secret(settings: Settings) -> str:
    return settings.admin_token.get_secret_value() if settings.admin_token else _FALLBACK_SECRET


def _all_changes(repo: Repository, since: datetime) -> list[PresenceChange]:
    return [
        PresenceChange(str(r.payload["mac"]).lower(), bool(r.payload["online"]), r.observed_at)
        for r in repo.list_records("network", "presence_change", since)
        if r.payload.get("mac")
    ]


def _meal_events(repo: Repository, first: datetime, tz: ZoneInfo) -> list[MealEvent]:
    events: list[MealEvent] = []
    for r in repo.list_records("gcal", "event_history"):
        p = r.payload
        if p.get("all_day") or not p.get("start") or not p.get("end"):
            continue
        start = datetime.fromisoformat(str(p["start"]))
        end = datetime.fromisoformat(str(p["end"]))
        if start.tzinfo is None:
            start, end = start.replace(tzinfo=tz), end.replace(tzinfo=tz)
        if start < first:
            continue
        events.append(
            MealEvent(
                start,
                end,
                str(p.get("summary") or ""),
                str(p.get("location") or ""),
                int(p.get("other_attendees") or 0),
                False,
                bool(p.get("declined")),
            )
        )
    return events


def has_network_history(repo: Repository) -> bool:
    return bool(repo.list_records("network", "presence_change")[:1])


def compute_days(repo: Repository, settings: Settings, now: datetime) -> list[CompanyDay]:
    """The ledger days of the last 8 weeks (only days with company or a shared meal)."""
    tz = ZoneInfo(settings.timezone)
    first_day = window_start(now.astimezone(tz).date())
    first = datetime.combine(first_day, time.min, tz)
    changes = _all_changes(repo, first - _LOOKBACK_MARGIN)
    owner_macs = {m.lower() for m in settings.presence_device_mac_list}
    owner = [
        iv
        for mac, ivs in online_intervals([c for c in changes if c.mac in owner_macs], now).items()
        for iv in ivs
    ]
    known = [m for m, lab in repo.list_device_labels().items() if lab.known]
    found = visits(
        {c.mac for c in changes},
        changes,
        owner,
        set(known) | owner_macs,
        now,
        tz,
        _secret(settings),
    )
    meals = shared_meals(_meal_events(repo, first, tz), tz)
    return [d for d in dedupe(found, meals, tz) if d.day >= first_day]


def store_company(repo: Repository, settings: Settings, clock: Clock) -> None:
    """Recompute, replace the window's day rows, upsert weekly rollups, prune. Caller commits."""
    now = clock.now()
    today = now.astimezone(ZoneInfo(settings.timezone)).date()
    if not has_network_history(repo):
        return
    first_day = window_start(today)
    days = compute_days(repo, settings, now)
    session = repo.session
    session.execute(delete(CompanyDayRow).where(CompanyDayRow.day >= first_day))
    for d in days:
        session.execute(
            insert(CompanyDayRow).values(
                day=d.day,
                evening_with_company=d.evenings_with_company,
                shared_meals=d.shared_meals,
                visit_minutes=d.visit_minutes,
                guest_hashes=list(d.guest_hashes),
            )
        )
    session.flush()
    stored = [
        CompanyDay(
            r.day, r.evening_with_company, r.shared_meals, r.visit_minutes, tuple(r.guest_hashes)
        )
        for r in session.scalars(select(CompanyDayRow).where(CompanyDayRow.day >= first_day))
    ]
    totals = {t.week_start: t for t in rollup(stored)}
    week = first_day
    while week <= week_start_of(today):
        t = totals.get(week) or WeekTotals(week, 0, 0, 0.0, 0)
        values = {
            "evenings_with_company": t.evenings_with_company,
            "shared_meals": t.shared_meals,
            "visit_hours": t.visit_hours,
            "guest_devices": t.guest_devices,
        }
        session.execute(
            insert(CompanyWeekRow)
            .values(week_start=week, **values)
            .on_conflict_do_update(index_elements=["week_start"], set_=values)
        )
        week += timedelta(weeks=1)
    session.execute(
        delete(CompanyDayRow).where(CompanyDayRow.day < today - timedelta(days=RETENTION_DAYS))
    )


def make_company_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    def run_once() -> None:
        with open_repo() as repo:
            store_company(repo, settings, clock)
            repo.session.commit()

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("company ledger failed")

    return job
