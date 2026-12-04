from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.store.repo import Repository

router = APIRouter()

MAX_DAYS = 400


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
