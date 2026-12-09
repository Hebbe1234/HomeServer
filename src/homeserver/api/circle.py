from datetime import date
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from homeserver.api.weather import get_repo
from homeserver.circle import (
    CircleEntry,
    CircleRow,
    circle_notes,
    get_circle,
    review_rows,
    week_slots,
)
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.repo import CirclePerson, Repository

router = APIRouter()


class CircleEntryOut(BaseModel):
    name: str
    last_seen: date
    typical_gap_days: float
    ratio: float
    count: int
    target_gap_days: int | None
    person_id: int | None
    birthday_id: int | None
    free_slots: list[str] = []  # only with ?slots=true
    line: str | None = None  # only with ?slots=true: ready-made one-line phrasing


class CircleOut(BaseModel):
    people: list[CircleEntryOut]
    notes: list[str] = []


class CirclePersonOut(BaseModel):
    id: int
    name: str
    aliases: list[str]
    muted: bool
    target_gap_days: int | None
    birthday_id: int | None


class CirclePersonIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    aliases: list[str] = []
    muted: bool = False
    target_gap_days: int | None = None
    birthday_id: int | None = None


class CirclePersonPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    aliases: list[str] | None = None
    muted: bool | None = None
    target_gap_days: int | None = None


def circle_body(
    entries: list[CircleEntry], notes: list[str] | None = None, rows: list[CircleRow] | None = None
) -> CircleOut:
    """`rows` (top entries with free slots) fill `free_slots` and `line` of the first entries."""
    people = [CircleEntryOut(**vars(e)) for e in entries]
    for person, row in zip(people, rows or [], strict=False):
        person.free_slots, person.line = row.free_slots, row.line
    return CircleOut(people=people, notes=notes or [])


def _out(p: CirclePerson) -> CirclePersonOut:
    return CirclePersonOut(
        id=p.id,
        name=p.name,
        aliases=list(p.aliases),
        muted=p.muted,
        target_gap_days=p.target_gap_days,
        birthday_id=p.birthday_id,
    )


@router.get("/circle")
def circle(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    all: Annotated[bool, Query()] = False,
    slots: Annotated[bool, Query()] = False,
) -> CircleOut:
    """People you have not seen for more than 1.3 of your usual gap (everyone with enough history
    with `?all=true`), most overdue first. With `?slots=true` the top 3 also carry `free_slots` and
    a ready-made `line` (free evenings and weekend afternoons of the next 7 days). Birthday people
    are included without any setup; muted people never appear."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    entries = get_circle(repo, settings, clock, None if all else 1.3)
    rows = None
    if slots and entries:
        today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
        rows = review_rows(entries, week_slots(repo, settings, clock), today)
    return circle_body(entries, circle_notes(repo, settings, clock), rows)


@router.get("/circle/people")
def list_circle_people(repo: Annotated[Repository, Depends(get_repo)]) -> list[CirclePersonOut]:
    """Extra people and birthday-person overrides, including muted ones."""
    return [_out(p) for p in repo.list_circle_people()]


@router.post("/circle/people", status_code=201)
def add_circle_person(
    body: CirclePersonIn, repo: Annotated[Repository, Depends(get_repo)]
) -> CirclePersonOut:
    try:
        return _out(
            repo.add_circle_person(
                body.name,
                aliases=body.aliases,
                muted=body.muted,
                target_gap_days=body.target_gap_days,
                birthday_id=body.birthday_id,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.patch("/circle/people/{person_id}")
def update_circle_person(
    person_id: int, body: CirclePersonPatch, repo: Annotated[Repository, Depends(get_repo)]
) -> CirclePersonOut:
    fields = body.model_dump(exclude_unset=True)
    if fields.get("name", "") is None or fields.get("aliases", []) is None:
        raise HTTPException(status_code=422, detail="name and aliases cannot be null")
    if fields.get("muted", False) is None:
        raise HTTPException(status_code=422, detail="muted cannot be null")
    try:
        person = repo.update_circle_person(person_id, **fields)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if person is None:
        raise HTTPException(status_code=404, detail="no such person")
    return _out(person)


@router.delete("/circle/people/{person_id}", status_code=204)
def delete_circle_person(
    person_id: int, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    if not repo.delete_circle_person(person_id):
        raise HTTPException(status_code=404, detail="no such person")
    return Response(status_code=204)
