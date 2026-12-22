from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.dev_activity import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.lumps import LumpsResult, review_line
from homeserver.queries import BudgetSummary, get_budget_summary, get_lumps
from homeserver.store.repo import Repository

router = APIRouter()


class BudgetCategoryOut(BaseModel):
    name: str
    budgeted: float
    activity: float
    remaining: float
    overspent: bool


class BudgetGroupOut(BaseModel):
    name: str
    budgeted: float
    activity: float
    remaining: float
    categories: list[BudgetCategoryOut]


class BudgetAccountOut(BaseModel):
    name: str
    type: str
    balance: float
    on_budget: bool


class BudgetScheduledOut(BaseModel):
    date: str
    amount: float
    category: str | None


class Budget(BaseModel):
    """Budget aggregates only: no individual transactions, payees or memos."""

    currency: str | None
    month: str | None
    day_of_month: int
    days_in_month: int
    month_share: float
    budgeted: float
    spent: float
    spent_share: float | None
    groups: list[BudgetGroupOut]
    accounts: list[BudgetAccountOut]
    scheduled: list[BudgetScheduledOut]
    as_of: datetime | None
    stale: bool

    @classmethod
    def from_result(cls, result: BudgetSummary) -> "Budget":
        return cls.model_validate(result, from_attributes=True)


@router.get("/budget")
def budget(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> Budget:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return Budget.from_result(get_budget_summary(repo, settings, clock))


class LumpCategoryOut(BaseModel):
    category: str
    expected: float
    evidence_dates: list[date]
    yearly: bool


class LumpMonthOut(BaseModel):
    month: str
    low: float
    high: float
    expected: float
    categories: list[LumpCategoryOut]


class Lumps(BaseModel):
    """Expected lumpy months: category names, amounts and dates only, never payees or memos."""

    state: str  # ok, insufficient_history or no_data
    reason: str | None
    months: list[LumpMonthOut]
    set_aside_per_month: float
    summary: str
    review_line: str | None = None  # the short Danish line, null unless a month is lumpy

    @classmethod
    def from_result(cls, result: LumpsResult) -> "Lumps":
        out = cls.model_validate(result, from_attributes=True)
        out.review_line = review_line(result)
        return out


@router.get("/budget/lumps")
def lumps(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> Lumps:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    return Lumps.from_result(get_lumps(repo, settings, clock))
