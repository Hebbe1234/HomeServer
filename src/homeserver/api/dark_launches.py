from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.dark_launches import DarkItem, latest_report
from homeserver.store.repo import Repository

router = APIRouter()


class DarkItemOut(BaseModel):
    name: str
    missing: list[str]
    dark_days: int
    regressed: bool
    owner_step: str
    issue: int | None = None

    @classmethod
    def from_item(cls, i: DarkItem) -> "DarkItemOut":
        return cls(**{**vars(i), "missing": list(i.missing)})


class DarkLaunchesOut(BaseModel):
    """Features that are built but not running because settings are missing (names only), from
    the latest start-up snapshot. `parked` counts the ones switched off on purpose."""

    entries: list[DarkItemOut]
    parked: int
    total: str


def build_dark_launches(repo: Repository) -> DarkLaunchesOut:
    r = latest_report(repo)
    return DarkLaunchesOut(
        entries=[DarkItemOut.from_item(i) for i in r.items], parked=r.parked, total=r.total
    )


@router.get("/dark-launches")
def dark_launches(repo: Annotated[Repository, Depends(get_repo)]) -> DarkLaunchesOut:
    return build_dark_launches(repo)
