from collections.abc import Iterable
from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from homeserver.api.auth import _require_session
from homeserver.api.weather import get_repo
from homeserver.store.repo import Repository

router = APIRouter()

MAX_DAYS = 400
WEEK_DAYS = 7
BASELINE_WEEKS = 4
SPIKE_FACTOR = 5  # this week's reads must exceed this many times the token's own weekly average


class ExposureDay(BaseModel):
    day: date
    token: str
    tool: str
    sensitivity: str
    calls: int
    errors: int
    rows: int
    bytes: int


class ExposureOut(BaseModel):
    since: date
    days: list[ExposureDay]


@router.get("/admin/exposure", response_model=ExposureOut)
def exposure(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    days: Annotated[int, Query(ge=1, le=MAX_DAYS, description="how many days back")] = 30,
) -> ExposureOut:
    """Who called which tool on which sensitivity level, per day (metadata only).

    Needs the admin scope (see PATH_SCOPES in core/auth.py)."""
    since = request.app.state.clock.now().date() - timedelta(days=days - 1)
    return ExposureOut(
        since=since,
        days=[
            ExposureDay(
                day=r.day,
                token=r.token_name,
                tool=r.tool,
                sensitivity=r.sensitivity,
                calls=r.calls,
                errors=r.errors,
                rows=r.rows,
                bytes=r.bytes,
            )
            for r in repo.list_mcp_daily(since)
        ],
    )


def summarize_week(rows: Iterable[Any], today: date) -> list[dict[str, Any]]:
    """Per token: reads per sensitivity over the last 7 days, and a flag where a level jumped.

    A level is flagged when this week's calls are more than SPIKE_FACTOR times the token's own
    average week over the BASELINE_WEEKS before it. No history on that level means no flag (a
    brand new pair is the novelty alert's business, not a spike). Counts only, no tool names.
    """
    week_start = today - timedelta(days=WEEK_DAYS - 1)
    base_start = week_start - timedelta(days=WEEK_DAYS * BASELINE_WEEKS)
    week: dict[str, dict[str, int]] = {}
    base: dict[tuple[str, str], int] = {}
    for r in rows:
        if r.day >= week_start:
            level = week.setdefault(r.token_name, {})
            level[r.sensitivity] = level.get(r.sensitivity, 0) + r.calls
        elif r.day >= base_start:
            key = (r.token_name, r.sensitivity)
            base[key] = base.get(key, 0) + r.calls
    out: list[dict[str, Any]] = []
    for name in sorted(week):
        levels = []
        for sensitivity, calls in sorted(week[name].items()):
            average = base.get((name, sensitivity), 0) / BASELINE_WEEKS
            spike = average > 0 and calls > SPIKE_FACTOR * average
            levels.append({"sensitivity": sensitivity, "calls": calls, "spike": spike})
        out.append({"token": name, "levels": levels, "spike": any(x["spike"] for x in levels)})
    return out


@router.get("/auth/exposure")
def week_exposure(request: Request) -> JSONResponse:
    """The Access page's exposure section: this week per token and sensitivity (browser session)."""
    _require_session(request, write=False)
    today = request.app.state.clock.now().date()
    since = today - timedelta(days=WEEK_DAYS * (BASELINE_WEEKS + 1) - 1)
    with request.app.state.open_repo() as repo:
        rows = repo.list_mcp_daily(since)
    return JSONResponse(
        {
            "week_start": str(today - timedelta(days=WEEK_DAYS - 1)),
            "tokens": summarize_week(rows, today),
        },
        headers={"Cache-Control": "no-store"},
    )
