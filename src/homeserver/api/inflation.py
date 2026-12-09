from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.dev_activity import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.inflation import inflation_sentence
from homeserver.queries import PersonalInflationResult, get_personal_inflation
from homeserver.store.repo import Repository

router = APIRouter()


class InflationCategoryOut(BaseModel):
    name: str
    weight: float
    price_change_pct: float
    contribution_pct: float
    allowance_change_pct: float | None
    behind_allowance: bool | None


class Inflation(BaseModel):
    """Budget-weighted price change; budget aggregates only, no payees or transactions."""

    state: str  # ok, no_mapping or no_data
    summary: str
    line: str | None  # the one-sentence review line; None without data
    period: str | None
    personal_pct: float | None
    headline_pct: float | None
    largest_contributor: str | None
    categories: list[InflationCategoryOut]
    missing: list[str]
    attribution: str
    as_of: datetime | None
    stale: bool

    @classmethod
    def from_result(cls, result: PersonalInflationResult) -> "Inflation":
        i = result.inflation
        return cls(
            state=i.state,
            summary=i.summary,
            line=inflation_sentence(i),
            period=i.period,
            personal_pct=i.personal_pct,
            headline_pct=i.headline_pct,
            largest_contributor=i.largest_contributor,
            categories=[
                InflationCategoryOut.model_validate(c, from_attributes=True) for c in i.categories
            ],
            missing=i.missing,
            attribution=result.attribution,
            as_of=result.as_of,
            stale=result.stale,
        )


@router.get("/inflation")
def inflation(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> Inflation:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return Inflation.from_result(get_personal_inflation(repo, settings, clock))
