"""GET /taste, GET /taste.md and the admin strike/unstrike routes for the taste ledger.

Struck rows are left out of the stats and of both outputs; stats are computed on every read.
"""

import hmac
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Request, Response
from pydantic import BaseModel

from homeserver.api.dev_activity import get_repo
from homeserver.core.clock import Clock
from homeserver.store.repo import Repository
from homeserver.taste import (
    TasteDecision,
    TasteRow,
    ThemeStat,
    render_taste_md,
    theme_stats,
)

router = APIRouter()
ACTOR = "admin"
RECENT_LIMIT = 30


class ThemeStatOut(BaseModel):
    theme: str
    approved: int
    rejected: int
    parked: int
    waiting: int
    approval_rate: float | None
    sample_size: int
    too_few: bool


class DecisionOut(BaseModel):
    issue_number: int
    title: str
    outcome: str
    themes: list[str]
    days_waited: int
    owner_quote: str | None


class TasteOut(BaseModel):
    themes: list[ThemeStatOut]
    recent: list[DecisionOut]
    refreshed_at: datetime | None


def load(repo: Repository) -> tuple[list[ThemeStat], list[TasteDecision], datetime | None]:
    rows = [r for r in repo.list_taste_rows() if not r.struck]
    stats = theme_stats(TasteRow(list(r.themes), r.outcome, False) for r in rows)
    decisions = [
        TasteDecision(
            r.issue_number,
            r.title,
            r.outcome,
            list(r.themes),
            r.days_waited,
            r.owner_quote,
            r.decided_at or r.created_at,
        )
        for r in rows
    ]
    return stats, decisions, max((r.refreshed_at for r in rows), default=None)


def get_taste(repo: Repository) -> TasteOut:
    stats, decisions, refreshed = load(repo)
    recent = sorted(decisions, key=lambda d: d.sort_at, reverse=True)[:RECENT_LIMIT]
    return TasteOut(
        themes=[
            ThemeStatOut(**vars(s), sample_size=s.approved + s.rejected + s.parked + s.waiting)
            for s in stats
        ],
        recent=[
            DecisionOut(
                issue_number=d.issue_number,
                title=d.title,
                outcome=d.outcome,
                themes=d.themes,
                days_waited=d.days_waited,
                owner_quote=d.owner_quote,
            )
            for d in recent
        ],
        refreshed_at=refreshed,
    )


@router.get("/taste")
def taste(repo: Annotated[Repository, Depends(get_repo)]) -> TasteOut:
    """Per-theme counts and approval rate, recent decisions with owner quotes; struck excluded."""
    return get_taste(repo)


@router.get("/taste.md")
def taste_md(repo: Annotated[Repository, Depends(get_repo)]) -> Response:
    """Short markdown (about 6 KB at most) for the ideas and breakdown agents."""
    stats, decisions, _ = load(repo)
    return Response(
        content=render_taste_md(stats, decisions), media_type="text/markdown; charset=utf-8"
    )


def admin_guard(request: Request, x_admin_token: Annotated[str | None, Header()] = None) -> None:
    """Same guard as the other admin routes: 404 when no admin token is set, 401 when wrong."""
    settings = request.app.state.settings
    if settings.admin_token is None:
        raise HTTPException(status_code=404, detail="Not Found")
    expected = settings.admin_token.get_secret_value().encode()
    if not hmac.compare_digest((x_admin_token or "").encode(), expected):
        raise HTTPException(status_code=401, detail="Invalid or missing admin token")


def _set(issue: int, struck: bool, request: Request, repo: Repository) -> Response:
    changed = repo.set_taste_struck(issue, struck)
    if changed is None:
        raise HTTPException(status_code=404, detail="No such taste decision")
    clock: Clock = request.app.state.clock
    if changed:
        repo.add_audit(
            at=clock.now(),
            actor=ACTOR,
            action="taste-strike" if struck else "taste-unstrike",
            issue_number=issue,
            previous_labels=[],
        )
    repo.session.commit()
    return Response(status_code=204)


ISSUE = Path(ge=1)


@router.post("/admin/taste/{issue}/strike", status_code=204, dependencies=[Depends(admin_guard)])
def strike(
    issue: Annotated[int, ISSUE], request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    return _set(issue, True, request, repo)


@router.post("/admin/taste/{issue}/unstrike", status_code=204, dependencies=[Depends(admin_guard)])
def unstrike(
    issue: Annotated[int, ISSUE], request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> Response:
    return _set(issue, False, request, repo)
