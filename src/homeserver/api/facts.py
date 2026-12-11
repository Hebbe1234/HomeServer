"""Facts ledger: the assumptions the hub runs on and when each was last confirmed (#1306)."""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.facts import FACTS_BY_KEY, facts_status
from homeserver.store.repo import Repository

router = APIRouter(prefix="/facts")


def build_facts(repo: Repository, now: datetime) -> dict[str, Any]:
    facts = facts_status(repo.list_fact_confirmations(), now)
    return {"facts": facts, "due_count": sum(1 for f in facts if f["due"])}


def confirm_fact(repo: Repository, clock: Clock, key: str) -> dict[str, Any]:
    """Reset the clock for `key`; raises KeyError for a key that is not in the registry."""
    fact = FACTS_BY_KEY[key]
    now = clock.now()
    repo.confirm_fact(fact.key, now)
    repo.session.commit()
    return {"key": fact.key, "confirmed_at": now.isoformat()}


@router.get("")
def get_facts(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> dict[str, Any]:
    """Every registry fact with last confirmed, due date, dependents and a `due` flag."""
    return build_facts(repo, request.app.state.clock.now())


@router.post("/{key}/confirm")
def post_confirm(
    key: str, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> dict[str, Any]:
    """Confirm the fact is still true: resets its review clock."""
    try:
        return confirm_fact(repo, request.app.state.clock, key)
    except KeyError:
        raise HTTPException(status_code=404, detail="unknown fact") from None
