from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.store.repo import Repository
from homeserver.wish_log import BROKEN_DAYS, WishRow, build_wish_log

router = APIRouter()


def build_wish_log_out(repo: Repository, clock: Clock) -> dict[str, Any]:
    now = clock.now()
    rows = [
        WishRow(r.ts, r.kind, r.name, r.outcome, r.term)
        for r in repo.wish_events_since(now - timedelta(days=BROKEN_DAYS))
    ]
    return build_wish_log(rows, now)


@router.get("/wish-log")
def wish_log(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> dict[str, Any]:
    """What the owner asked for that the hub could not give, over the last 7 days."""
    return build_wish_log_out(repo, request.app.state.clock)
