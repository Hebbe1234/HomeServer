from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.person_card import Found, PersonCard, find_person, guests_present, person_card
from homeserver.store.repo import Repository

router = APIRouter()


class BirthdayOut(BaseModel):
    month: int
    day: int
    next_date: date
    days_until: int
    turning: int | None
    notes: str | None


class CircleOut(BaseModel):
    last_seen: date
    typical_gap_days: float
    ratio: float
    count: int
    target_gap_days: int | None


class EventOut(BaseModel):
    day: date
    summary: str


class PersonCardOut(BaseModel):
    name: str
    aliases: list[str]
    person_id: int | None
    birthday_id: int | None
    birthday: BirthdayOut | None = None
    gift_ideas: list[str] | None = None
    circle: CircleOut | None = None
    recent_events: list[EventOut] | None = None


def card_body(card: PersonCard) -> PersonCardOut:
    return PersonCardOut(
        name=card.name,
        aliases=list(card.aliases),
        person_id=card.person_id,
        birthday_id=card.birthday_id,
        birthday=BirthdayOut(**vars(card.birthday)) if card.birthday else None,
        gift_ideas=card.gift_ideas,
        circle=CircleOut(**vars(card.circle)) if card.circle else None,
        recent_events=[EventOut(**vars(e)) for e in card.recent_events]
        if card.recent_events
        else None,
    )


def _render(request: Request, repo: Repository, found: Found | None) -> PersonCardOut:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    # Same answer as an unknown person, so guests cannot tell the hub tracks anyone.
    if found is None or guests_present(repo, settings, clock):
        raise HTTPException(status_code=404, detail="no such person")
    return card_body(person_card(repo, settings, clock, found))


@router.get("/people")
def person_by_name(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    name: str | None = None,
    birthday_id: int | None = None,
) -> PersonCardOut:
    """The card of the person with this name (first name, alias or full birthday name) or
    birthday id; 404 when unknown, muted or while guest mode is on. Empty sections are left out."""
    if name is None and birthday_id is None:
        raise HTTPException(status_code=422, detail="give name or birthday_id")
    return _render(request, repo, find_person(repo, name=name, birthday_id=birthday_id))


@router.get("/people/{person_id}")
def person_by_id(
    person_id: int, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> PersonCardOut:
    """The card of the Circle person with this id; 404 when unknown, muted or in guest mode."""
    return _render(request, repo, find_person(repo, circle_id=person_id))
