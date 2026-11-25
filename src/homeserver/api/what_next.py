from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import TasteProfile, get_taste_profile
from homeserver.store.repo import Repository

router = APIRouter()

GUIDANCE = (
    "Recommend 3 titles that are not in `watched` (films) or already borrowed or reserved "
    "(books), drawn from your own knowledge. Fit the time available and the mood, lean on the "
    "favourites and avoid what was disliked, and say briefly why each one suits."
)


class TitleOut(BaseModel):
    title: str
    year: int | None = None
    rating: float | None = None
    author: str | None = None
    watched: date | None = None


class ProfileOut(BaseModel):
    kind: Literal["film", "book"]
    watched: list[TitleOut]
    favourites: list[TitleOut]
    disliked: list[TitleOut]
    recent: list[TitleOut]
    rating_distribution: dict[str, int]
    count: int
    loans: list[TitleOut]
    reservations: list[TitleOut]
    as_of: datetime | None
    stale: bool

    @classmethod
    def from_result(cls, p: TasteProfile) -> "ProfileOut":
        def titles(items: list) -> list[TitleOut]:  # type: ignore[type-arg]
            return [TitleOut(**vars(t)) for t in items]

        return cls(
            kind=p.kind,
            watched=titles(p.watched),
            favourites=titles(p.favourites),
            disliked=titles(p.disliked),
            recent=titles(p.recent),
            rating_distribution=p.rating_distribution,
            count=p.count,
            loans=titles(p.loans),
            reservations=titles(p.reservations),
            as_of=p.as_of,
            stale=p.stale,
        )


class WhatNextRequest(BaseModel):
    minutes: int | None
    mood: str | None


class WhatNext(BaseModel):
    profile: ProfileOut
    request: WhatNextRequest
    guidance: str


def build_what_next(profile: TasteProfile, minutes: int | None, mood: str | None) -> WhatNext:
    return WhatNext(
        profile=ProfileOut.from_result(profile),
        request=WhatNextRequest(minutes=minutes, mood=mood),
        guidance=GUIDANCE,
    )


@router.get("/what-next")
def what_next(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    kind: Literal["film", "book"] = "film",
    minutes: Annotated[int | None, Query(ge=1, le=1440)] = None,
    mood: Annotated[str | None, Query(max_length=200)] = None,
) -> WhatNext:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return build_what_next(get_taste_profile(repo, settings, clock, kind), minutes, mood)
