from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.errand_walk import get_errand_walk_text
from homeserver.queries import LibraryResult, LoanResult, get_library
from homeserver.store.repo import Repository

router = APIRouter()


class LoanForecastOut(BaseModel):
    verdict: Literal["on_pace", "behind", "unknown"]
    finish_date: date | None = None
    slack_days: int | None = None
    renew_by: date | None = None
    pace_pages_per_day: float | None = None
    progress_known: bool = False


class LoanOut(BaseModel):
    id: str
    title: str
    due: date
    overdue: bool
    loan_date: date | None = None
    renewable: bool | None = None
    renewal_reasons: list[str] | None = None
    loan_type: str | None = None
    author: str | None = None
    loan_forecast: LoanForecastOut | None = None
    missing_on_storygraph: bool | None = None


class ReservationOut(BaseModel):
    id: str
    title: str
    state: str
    pickup_by: date | None
    number_in_queue: int | None = None
    pickup_branch: str | None = None
    reserved_on: date | None = None


def _loan_out(loan: LoanResult) -> LoanOut:
    fields = {
        k: v
        for k, v in vars(loan).items()
        if k != "loan_forecast" and not (k == "missing_on_storygraph" and v is None)
    }
    if loan.loan_forecast is not None:
        fields["loan_forecast"] = LoanForecastOut(**vars(loan.loan_forecast))
    return LoanOut(**fields)


class LibraryStatus(BaseModel):
    loans: list[LoanOut]
    reservations: list[ReservationOut]
    next_due: date | None
    overdue_count: int
    ready_count: int
    reservations_total: int
    as_of: datetime
    stale: bool
    loans_total: int = 0
    errand_walk: str | None = None  # suggested errand walk; absent when there is none

    @classmethod
    def from_result(cls, result: LibraryResult, errand_walk: str | None = None) -> "LibraryStatus":
        extra = {"errand_walk": errand_walk} if errand_walk else {}
        return cls(
            loans=[_loan_out(x) for x in result.loans],
            reservations=[ReservationOut(**vars(x)) for x in result.reservations],
            next_due=result.next_due,
            overdue_count=result.overdue_count,
            ready_count=result.ready_count,
            reservations_total=result.reservations_total,
            as_of=result.as_of,
            stale=result.stale,
            loans_total=result.loans_total,
            **extra,
        )


@router.get("/library", response_model_exclude_unset=True)
def library_status(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> LibraryStatus:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    result = get_library(repo, settings, clock)
    if result is None:
        raise HTTPException(status_code=404, detail="no library data yet")
    return LibraryStatus.from_result(result, get_errand_walk_text(repo, settings, clock))
