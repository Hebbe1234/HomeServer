from datetime import datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, Response

from homeserver.api.films import get_repo
from homeserver.calendar_feed import (
    FeedBirthday,
    FeedGoal,
    FeedLoan,
    FeedPencil,
    FeedReservation,
    FeedTripwire,
    build_calendar,
)
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.pencilled import get_pencilled
from homeserver.queries import get_library, upcoming_birthdays
from homeserver.store.repo import Repository

router = APIRouter(prefix="/feed")

TRIPWIRE_DAYS = 14  # a fired tripwire stays in the feed this long
CACHE_SECONDS = 900  # clients may reuse a copy, and the hub rebuilds at most this often


def gather(repo: Repository, settings: Settings, clock: Clock) -> str:
    """Build the calendar from what the hub currently knows, filtered by the FEED_* settings."""
    tz = ZoneInfo(settings.timezone)
    now = clock.now()
    today = now.astimezone(tz).date()
    birthdays: list[FeedBirthday] = []
    if settings.feed_include_birthdays:
        birthdays = [
            FeedBirthday(b.person_id or 0, b.name, b.date, b.turning)
            for b in upcoming_birthdays(repo, settings, clock, 365)
        ]
    goals: list[FeedGoal] = []
    if settings.feed_include_goals:
        goals = [FeedGoal(g.id, g.name, g.period_end) for g in repo.list_goals()]
        goals = [g for g in goals if g.end >= today]
    loans: list[FeedLoan] = []
    reservations: list[FeedReservation] = []
    if settings.feed_include_library and (library := get_library(repo, settings, clock)):
        loans = [FeedLoan(x.id, x.title, x.due) for x in library.loans]
        reservations = [
            FeedReservation(r.id, r.title, r.pickup_by)
            for r in library.reservations
            if r.state == "ready" and r.pickup_by is not None
        ]
    tripwires = [
        FeedTripwire(t.id, t.text, t.fired_at.astimezone(tz).date())
        for t in repo.list_tripwires("fired")
        if t.fired_at is not None and now - t.fired_at <= timedelta(days=TRIPWIRE_DAYS)
    ]
    return build_calendar(
        now,
        tz,
        birthdays=birthdays,
        goals=goals,
        loans=loans,
        reservations=reservations,
        include_titles=settings.feed_include_titles,
        gift_nudge_days=settings.feed_gift_nudge_days,
        tripwires=tripwires,
        pencilled=[
            FeedPencil(b.task_id, b.title, b.start, b.end)
            for b in get_pencilled(repo, settings, clock)
        ],
    )


@router.get("/calendar.ics")
def calendar_ics(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> Response:
    """The ICS feed; the middleware only lets a feed:read token (or a full credential) in."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    now = clock.now()
    cached: tuple[datetime, str] | None = getattr(request.app.state, "feed_cache", None)
    if cached is None or (now - cached[0]).total_seconds() >= CACHE_SECONDS or now < cached[0]:
        cached = (now, gather(repo, settings, clock))
        request.app.state.feed_cache = cached
    return Response(
        content=cached[1],
        media_type="text/calendar",
        headers={"Cache-Control": f"max-age={CACHE_SECONDS}"},
    )
