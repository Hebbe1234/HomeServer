from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.line_report import LineReport, Status, export_markdown, get_line
from homeserver.store.repo import Repository

router = APIRouter()


class OutageOut(BaseModel):
    start: datetime
    end: datetime
    minutes: int
    kind: str  # "isp" or "local"
    targets: list[str]


class CongestionOut(BaseModel):
    start_hour: int
    end_hour: int
    weekdays: list[int]  # Monday = 0
    days: int


class SeriesPointOut(BaseModel):
    at: datetime
    target: str
    median_ms: float | None
    failures: int
    count: int


class LineOut(BaseModel):
    """How good the home internet line is: the week's verdict (None when fine), the outages and
    slow evening windows of the last 7 days and the last 24 hours as 15-minute latency points."""

    status: Status  # ok, no_data (no probe in 24 h) or disabled
    verdict: str | None = None
    outages: list[OutageOut] = []
    congestion: list[CongestionOut] = []
    series: list[SeriesPointOut] = []

    @classmethod
    def from_report(cls, r: LineReport) -> "LineOut":
        return cls(
            status=r.status,
            verdict=r.verdict,
            outages=[
                OutageOut(
                    start=o.start,
                    end=o.end,
                    minutes=o.minutes,
                    kind=o.kind,
                    targets=list(o.targets),
                )
                for o in r.outages
            ],
            congestion=[
                CongestionOut(
                    start_hour=c.start_hour,
                    end_hour=c.end_hour,
                    weekdays=list(c.weekdays),
                    days=c.days,
                )
                for c in r.congestion
            ],
            series=[
                SeriesPointOut(
                    at=p.at,
                    target=p.target,
                    median_ms=p.median_ms,
                    failures=p.failures,
                    count=p.count,
                )
                for p in r.series
            ],
        )


def build_line(repo: Repository, settings: Settings, clock: Clock) -> LineOut:
    return LineOut.from_report(get_line(repo, settings, clock))


@router.get("/line")
def line(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> LineOut:
    """The line verdict, outages, slow evening windows and the last 24 hours of latency."""
    return build_line(repo, request.app.state.settings, request.app.state.clock)


@router.get("/line/export", response_class=PlainTextResponse)
def line_export(
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
    month: Annotated[
        str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM; default now")
    ] = None,
) -> PlainTextResponse:
    """The month as markdown evidence for the ISP: outages with timestamps and slow evenings."""
    if not request.app.state.settings.line_enabled:
        raise HTTPException(status_code=404, detail="line quality is not enabled")
    text = export_markdown(repo, request.app.state.settings, request.app.state.clock, month)
    return PlainTextResponse(text, media_type="text/markdown; charset=utf-8")
