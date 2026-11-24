from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import LibraryResult, get_library
from homeserver.store.repo import Repository

router = APIRouter()


class LoanOut(BaseModel):
    id: str
    title: str
    due: date
    overdue: bool


class ReservationOut(BaseModel):
    id: str
    title: str
    state: str
    pickup_by: date | None


class LibraryStatus(BaseModel):
    loans: list[LoanOut]
    reservations: list[ReservationOut]
    next_due: date | None
    overdue_count: int
    ready_count: int
    reservations_total: int
    as_of: datetime
    stale: bool

    @classmethod
    def from_result(cls, result: LibraryResult) -> "LibraryStatus":
        return cls(
            loans=[LoanOut(**vars(x)) for x in result.loans],
            reservations=[ReservationOut(**vars(x)) for x in result.reservations],
            next_due=result.next_due,
            overdue_count=result.overdue_count,
            ready_count=result.ready_count,
            reservations_total=result.reservations_total,
            as_of=result.as_of,
            stale=result.stale,
        )


@router.get("/library")
def library_status(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> LibraryStatus:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_library(repo, settings, clock)
    if result is None:
        raise HTTPException(status_code=404, detail="no library data yet")
    return LibraryStatus.from_result(result)
