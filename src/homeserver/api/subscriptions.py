from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.dev_activity import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_subscriptions
from homeserver.store.repo import Repository
from homeserver.subscription_pulse import SubscriptionsResult

router = APIRouter()


class SubscriptionOut(BaseModel):
    payee: str
    cadence: str  # monthly or yearly
    amount: float
    monthly_amount: float
    next_charge: date
    price_changed: bool
    previous_amount: float | None
    last_used: str  # ISO date, or "unknown" for a service the hub cannot observe
    unused_days: int | None
    not_used_in_60_days: bool


class Subscriptions(BaseModel):
    """Recurring charges found in the budget. Payees appear here only, never in budget output."""

    items: list[SubscriptionOut]
    monthly_total: float
    line: str | None
    as_of: datetime | None
    stale: bool

    @classmethod
    def from_result(cls, result: SubscriptionsResult) -> "Subscriptions":
        return cls(
            items=[SubscriptionOut.model_validate(i, from_attributes=True) for i in result.items],
            monthly_total=result.monthly_total,
            line=result.line,
            as_of=result.as_of,
            stale=result.stale,
        )


@router.get("/subscriptions")
def subscriptions(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Subscriptions:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return Subscriptions.from_result(get_subscriptions(repo, settings, clock))
