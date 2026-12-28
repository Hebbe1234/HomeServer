import asyncio
import logging
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.errand_walk import get_errand_walk_text
from homeserver.guest_mode import current_status
from homeserver.queries import LibraryResult, LoanResult, get_library
from homeserver.sources.base import Record
from homeserver.sources.library.client import LibraryAuthError, RenewOutcome
from homeserver.sources.library.source import SNAPSHOT_KIND, LibrarySource
from homeserver.store.repo import Repository

router = APIRouter()
log = logging.getLogger(__name__)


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


class RenewalOut(BaseModel):
    renewed: bool
    reasons: list[str]  # why the library refused, e.g. "deniedReserved"
    due: date | None
    previous_due: date


def _store_renewal(
    repo: Repository, loan_id: str, outcome: RenewOutcome, records: list[Record], now: datetime
) -> None:
    if records:
        for record in records:
            repo.upsert_record(record)
        repo.mark_success("library", now)
    elif outcome.due is not None:
        # The loans could not be re-read: patch the date, keeping the snapshot's own age.
        latest = repo.latest_record("library", SNAPSHOT_KIND)
        if latest is None:
            return
        loans = [
            {**x, "due": outcome.due.isoformat()} if x["id"] == loan_id else x
            for x in latest.payload["loans"]
        ]
        repo.upsert_record(
            Record(
                latest.source,
                latest.kind,
                latest.external_id,
                {**latest.payload, "loans": loans},
                latest.observed_at,
            )
        )
    repo.session.commit()


@router.post("/library/loans/{loan_id}/renew")
async def renew_loan(
    loan_id: str, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> RenewalOut:
    """Renew one loan at the library. A 502 means the outcome is unknown; it is not retried."""
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    guest = await asyncio.to_thread(current_status, repo, settings, clock.now())
    if guest.active:
        raise HTTPException(status_code=403, detail="not available in guest mode")
    source = next(
        (s for s in request.app.state.registry.all() if isinstance(s, LibrarySource)), None
    )
    if source is None:
        raise HTTPException(status_code=503, detail="the library is not configured")
    current = await asyncio.to_thread(get_library, repo, settings, clock)
    loan = next((x for x in current.loans if x.id == loan_id), None) if current else None
    if loan is None:
        raise HTTPException(status_code=404, detail="unknown loan")
    try:
        outcome, records = await source.renew(loan_id)
    except LibraryAuthError:
        # Raised before the renewal request, so nothing was renewed.
        raise HTTPException(status_code=503, detail="library login failed") from None
    except Exception as exc:
        log.warning("library renewal failed: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="library request failed") from None
    await asyncio.to_thread(_store_renewal, repo, loan_id, outcome, records, clock.now())
    renewed = "renewed" in outcome.statuses
    return RenewalOut(
        renewed=renewed,
        reasons=[x for x in outcome.statuses if x != "renewed"],
        due=outcome.due,
        previous_due=loan.due,
    )
