from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import upcoming_birthdays
from homeserver.store.repo import GiftIdea, Person, Repository

router = APIRouter(prefix="/birthdays")


class GiftIdeaOut(BaseModel):
    id: int
    text: str
    done: bool


class PersonOut(BaseModel):
    id: int
    name: str
    month: int
    day: int
    year: int | None
    notes: str | None
    gift_ideas: list[GiftIdeaOut]


class UpcomingOut(BaseModel):
    name: str
    date: date
    days_until: int
    turning: int | None
    notes: str | None
    gift_ideas: list[str]


class PersonIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    month: int
    day: int
    year: int | None = None
    notes: str | None = None


class GiftIn(BaseModel):
    text: str = Field(min_length=1)


def _gift_out(g: GiftIdea) -> GiftIdeaOut:
    return GiftIdeaOut(id=g.id, text=g.text, done=g.done)


def _person_out(repo: Repository, p: Person) -> PersonOut:
    return PersonOut(
        id=p.id,
        name=p.name,
        month=p.birth_month,
        day=p.birth_day,
        year=p.birth_year,
        notes=p.notes,
        gift_ideas=[_gift_out(g) for g in repo.list_gift_ideas(p.id)],
    )


@router.get("")
def upcoming(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    within: Annotated[int, Query(ge=0, le=366)] = 14,
) -> list[UpcomingOut]:
    """Birthdays in the next `within` days, soonest first (empty when there are none)."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return [
        UpcomingOut(
            name=b.name,
            date=b.date,
            days_until=b.days_until,
            turning=b.turning,
            notes=b.notes,
            gift_ideas=b.gift_ideas,
        )
        for b in upcoming_birthdays(repo, settings, clock, within)
    ]


@router.get("/people")
def people(repo: Annotated[Repository, Depends(get_repo)]) -> list[PersonOut]:
    return [_person_out(repo, p) for p in repo.list_people()]


@router.post("/people", status_code=201)
def add_person(
    body: PersonIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> PersonOut:
    clock: Clock = request.app.state.clock
    try:
        person = repo.add_person(
            body.name, body.month, body.day, body.year, body.notes, clock.now()
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    repo.session.commit()
    return _person_out(repo, person)


@router.delete("/people/{person_id}", status_code=204)
def delete_person(person_id: int, repo: Annotated[Repository, Depends(get_repo)]) -> Response:
    if not repo.delete_person(person_id):
        raise HTTPException(status_code=404, detail="unknown person")
    repo.session.commit()
    return Response(status_code=204)


@router.post("/people/{person_id}/gifts", status_code=201)
def add_gift(
    person_id: int,
    body: GiftIn,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
) -> GiftIdeaOut:
    clock: Clock = request.app.state.clock
    if not any(p.id == person_id for p in repo.list_people()):
        raise HTTPException(status_code=404, detail="unknown person")
    try:
        gift = repo.add_gift_idea(person_id, body.text, clock.now())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    repo.session.commit()
    return _gift_out(gift)


@router.delete("/gifts/{gift_id}", status_code=204)
def delete_gift(gift_id: int, repo: Annotated[Repository, Depends(get_repo)]) -> Response:
    if not repo.delete_gift_idea(gift_id):
        raise HTTPException(status_code=404, detail="unknown gift idea")
    repo.session.commit()
    return Response(status_code=204)
