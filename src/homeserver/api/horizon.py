from datetime import date
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.horizon import Horizon, HorizonItem, HorizonPick, build_horizon
from homeserver.queries import list_events
from homeserver.store.models import QuestRow
from homeserver.store.repo import Repository

router = APIRouter()


class HorizonItemOut(BaseModel):
    title: str
    date: date
    days_until: int
    source: str

    @classmethod
    def from_item(cls, item: HorizonItem) -> "HorizonItemOut":
        return cls(**vars(item))


class HorizonOut(BaseModel):
    """`next` is null when nothing nice is known at all; `empty` is true when nothing falls
    within `empty_days` days. `calendar_stale` warns that the calendar snapshot is old (or
    missing), so an empty horizon may be wrong."""

    next: HorizonItemOut | None
    items: list[HorizonItemOut]
    empty: bool
    empty_days: int
    calendar_stale: bool

    @classmethod
    def from_horizon(cls, h: Horizon, calendar_stale: bool) -> "HorizonOut":
        return cls(
            next=HorizonItemOut.from_item(h.next) if h.next else None,
            items=[HorizonItemOut.from_item(i) for i in h.items],
            empty=h.empty,
            empty_days=h.empty_days,
            calendar_stale=calendar_stale,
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
    horizon = build_horizon(
        snapshot.events if snapshot else [],
        repo.list_people(),
        picks,
        settings,
        now.astimezone(tz).date(),
    )
    stale = snapshot is None or snapshot.stale
    return HorizonOut.from_horizon(horizon, stale).model_dump(mode="json")


@router.get("/horizon")
def horizon(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> HorizonOut:
    """The next things to look forward to (keyword calendar events, birthdays, accepted
    quests) and whether the horizon is empty."""
    body = build_horizon_body(repo, request.app.state.settings, request.app.state.clock)
    return HorizonOut.model_validate(body)
