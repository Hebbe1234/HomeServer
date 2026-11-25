from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from homeserver.api.dev_activity import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import ClaudeUsageResult, get_claude_usage
from homeserver.store.repo import Repository

router = APIRouter()

Granularity = Literal["hour", "day", "week", "month", "auto"]

# Every cost here is an ESTIMATE from a price table in the settings (USD per million tokens), not
# what was billed. A model without a price counts as 0 and sets cost_estimated to false.


class UsageTotalsOut(BaseModel):
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    cost_estimated: bool


class UsageBucketOut(UsageTotalsOut):
    start: datetime
    end: datetime


class UsageBreakdownOut(UsageTotalsOut):
    key: str


class UsageKindOut(BaseModel):
    kind: str
    tokens: int
    estimated_cost_usd: float


class UsageHeadlineOut(BaseModel):
    period_start: datetime
    tokens: int
    estimated_cost_usd: float
    previous_tokens: int
    previous_estimated_cost_usd: float
    change_tokens_pct: float | None
    change_cost_pct: float | None


class UsageHeadlinesOut(BaseModel):
    this_hour: UsageHeadlineOut
    this_week: UsageHeadlineOut
    this_month: UsageHeadlineOut


class ClaudeUsage(BaseModel):
    granularity: str
    start: datetime
    end: datetime
    buckets: list[UsageBucketOut]
    totals: UsageTotalsOut
    by_model: list[UsageBreakdownOut]
    by_project: list[UsageBreakdownOut]
    by_token_kind: list[UsageKindOut]
    headlines: UsageHeadlinesOut

    @classmethod
    def from_result(cls, r: ClaudeUsageResult) -> "ClaudeUsage":
        return cls(
            granularity=r.granularity,
            start=r.start,
            end=r.end,
            buckets=[UsageBucketOut(**vars(b)) for b in r.buckets],
            totals=UsageTotalsOut(**vars(r.totals)),
            by_model=[UsageBreakdownOut(**vars(b)) for b in r.by_model],
            by_project=[UsageBreakdownOut(**vars(b)) for b in r.by_project],
            by_token_kind=[UsageKindOut(**vars(k)) for k in r.by_token_kind],
            headlines=UsageHeadlinesOut(
                this_hour=UsageHeadlineOut(**vars(r.headlines.this_hour)),
                this_week=UsageHeadlineOut(**vars(r.headlines.this_week)),
                this_month=UsageHeadlineOut(**vars(r.headlines.this_month)),
            ),
        )


@router.get("/claude-usage")
def claude_usage(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    granularity: Granularity = "auto",
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
) -> ClaudeUsage:
    settings: Settings = request.app.state.settings
    clock: Clock = request.app.state.clock
    try:
        result = get_claude_usage(repo, settings, clock, granularity, from_, to)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ClaudeUsage.from_result(result)
