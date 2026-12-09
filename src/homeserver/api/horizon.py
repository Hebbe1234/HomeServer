import logging
from datetime import date, datetime
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.horizon import Horizon, HorizonItem, HorizonPick, build_horizon
from homeserver.library_events import get_library_horizon_picks
from homeserver.queries import list_events
from homeserver.quest_state import HorizonSuggestion, horizon_suggestions
from homeserver.store.models import QuestRow
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)
router = APIRouter()


class HorizonItemOut(BaseModel):
    title: str
    date: date
    days_until: int
    source: str

    @classmethod
    def from_item(cls, item: HorizonItem) -> "HorizonItemOut":
        return cls(**vars(item))


class HorizonPickOut(BaseModel):
    id: str  # What's-on event id; its calendar file is `/whats-on/{id}/event.ics`
    title: str
    kind: str
    venue: str
    starts_at: datetime
    ends_at: datetime | None
    url: str | None
    price: float | None
    reasons: list[str]
    ics_url: str

    @classmethod
    def from_suggestion(cls, s: HorizonSuggestion) -> "HorizonPickOut":
        return cls(**vars(s), ics_url=f"/whats-on/{s.id}/event.ics")


class HorizonOut(BaseModel):
    """`next` is null when nothing nice is known at all; `empty` is true when nothing falls
    within `empty_days` days. `calendar_stale` warns that the calendar snapshot is old (or
    missing), so an empty horizon may be wrong. `picks` holds up to 3 What's-on suggestions for
    free evenings, only when the horizon is empty."""

    next: HorizonItemOut | None
    items: list[HorizonItemOut]
    empty: bool
    empty_days: int
    calendar_stale: bool
    picks: list[HorizonPickOut] = []

    @classmethod
    def from_horizon(
        cls, h: Horizon, calendar_stale: bool, picks: list[HorizonSuggestion] | None = None
    ) -> "HorizonOut":
        return cls(
            next=HorizonItemOut.from_item(h.next) if h.next else None,
            items=[HorizonItemOut.from_item(i) for i in h.items],
            empty=h.empty,
            empty_days=h.empty_days,
            calendar_stale=calendar_stale,
            picks=[HorizonPickOut.from_suggestion(p) for p in picks or []],
        )


def build_horizon_body(repo: Repository, settings: Settings, clock: Clock) -> dict[str, Any]:
    """The REST body (also used by the MCP tool)."""
    now = clock.now()
    tz = ZoneInfo(settings.timezone)
    snapshot = list_events(repo, settings, clock)
    stmt = select(QuestRow).where(QuestRow.status == "accepted", QuestRow.starts_at >= now)
    picks = [
        HorizonPick(row.title, row.starts_at.astimezone(tz).date())
        for row in repo.session.scalars(stmt)
    ]
    try:
        picks += get_library_horizon_picks(repo, settings, clock)
    except Exception:  # optional garnish: the horizon works without library events
        logger.warning("horizon: library events failed", exc_info=True)
    horizon = build_horizon(
        snapshot.events if snapshot else [],
        repo.list_people(),
        picks,
        settings,
        now.astimezone(tz).date(),
    )
    stale = snapshot is None or snapshot.stale
    suggestions = horizon_suggestions(repo, settings, clock) if horizon.empty else []
    return HorizonOut.from_horizon(horizon, stale, suggestions).model_dump(mode="json")


@router.get("/horizon")
def horizon(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> HorizonOut:
    """The next things to look forward to (keyword calendar events, birthdays, accepted
    quests) and whether the horizon is empty."""
    body = build_horizon_body(repo, request.app.state.settings, request.app.state.clock)
    return HorizonOut.model_validate(body)
