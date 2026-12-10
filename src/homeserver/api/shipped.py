from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from homeserver.api.dev_activity import get_repo
from homeserver.shipped_job import ShippedWeek, load_shipped
from homeserver.store.repo import Repository

router = APIRouter()

WEEK_PATTERN = r"^\d{4}-W\d{2}$"


class ShippedItemOut(BaseModel):
    area: str
    sentence: str
    link: str | None


class ShippedOut(BaseModel):
    week: str | None
    items: list[ShippedItemOut]
    generated_at: datetime | None

    @classmethod
    def from_result(cls, result: ShippedWeek) -> "ShippedOut":
        return cls(
            week=result.week,
            items=[ShippedItemOut(**vars(i)) for i in result.items],
            generated_at=result.generated_at,
        )


@router.get("/shipped")
def shipped(
    repo: Annotated[Repository, Depends(get_repo)],
    week: Annotated[str | None, Query(pattern=WEEK_PATTERN)] = None,
) -> ShippedOut:
    """What shipped in the latest stored week (or `?week=2026-W49`); empty before the first run."""
    return ShippedOut.from_result(load_shipped(repo, week))
