from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.ark import ark_link
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_event_dossier, list_events
from homeserver.store.repo import Repository

router = APIRouter()


class EventOut(BaseModel):
    id: str
    summary: str
    start: str
    end: str
    all_day: bool


class EventList(BaseModel):
    events: list[EventOut]
    as_of: datetime
    stale: bool


@router.get("/events")
def get_events(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> EventList:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = list_events(repo, settings, clock)
    if result is None:
        raise HTTPException(status_code=404, detail="no event data yet")
    return EventList(
        events=[EventOut(**vars(e)) for e in result.events],
        as_of=result.as_of,
        stale=result.stale,
    )


class RelatedOut(BaseModel):
    title: str
    ref: str
    day: date | None
    source: str


class PreviousOut(BaseModel):
    count: int
    last_date: date
    days_ago: int
    typical_minutes: int | None


class BirthdayOut(BaseModel):
    person_id: int
    name: str
    birthday: date
    days_after_event: int
    turning: int | None


class WeatherOut(BaseModel):
    temp_c: float
    precip_mm: float
    wind_kmh: float
    sunset: datetime | None


class PriceOut(BaseModel):
    median: float
    low: float
    high: float
    samples: int


class DossierOut(BaseModel):
    """What the hub knows about one event; sections with nothing to show are left out."""

    event_id: str
    previous: PreviousOut | None = None
    birthday: BirthdayOut | None = None
    weather: WeatherOut | None = None
    related: list[RelatedOut] | None = None
    price: PriceOut | None = None  # what this kind of event usually costs (3+ earlier samples)
    ark_url: str | None = None  # the local article when the event title is one; Ark on only


def build_dossier_body(
    repo: Repository, settings: Settings, clock: Clock, event_id: str
) -> DossierOut | None:
    """The REST body (also used by the MCP tool); None for an unknown event."""
    d = get_event_dossier(repo, settings, clock, event_id)
    if d is None:
        return None
    return DossierOut(
        event_id=d.event_id,
        previous=PreviousOut(**vars(d.previous)) if d.previous else None,
        birthday=BirthdayOut(**vars(d.birthday)) if d.birthday else None,
        weather=WeatherOut(**vars(d.weather)) if d.weather else None,
        related=[RelatedOut(**vars(r)) for r in d.related] or None,
        price=PriceOut(**vars(d.price)) if d.price else None,
        ark_url=ark_link(settings.ark_url, d.title, "da"),
    )


@router.get("/events/{event_id}/dossier", response_model_exclude_none=True)
def get_dossier(
    event_id: str, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> DossierOut:
    body = build_dossier_body(repo, request.app.state.settings, request.app.state.clock, event_id)
    if body is None:
        raise HTTPException(status_code=404, detail="unknown event")
    return body
