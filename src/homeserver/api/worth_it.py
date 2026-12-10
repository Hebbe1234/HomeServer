"""Worth it?: one past purchase to ask about, and the yes / meh / no answers (#1086).

The card comes from the stored YNAB transactions (see homeserver.worth_it); answers live in
`purchase_verdict`. Shared by REST and the MCP tool.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.api.films import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.price_tags import parse_categories
from homeserver.store.repo import Repository
from homeserver.worth_it import VERDICTS, next_worth_it_card, parse_purchases, validate_verdict

router = APIRouter(prefix="/worth-it")


class VerdictIn(BaseModel):
    verdict: str


class UnknownTransaction(Exception):
    pass


def build_worth_it(repo: Repository, settings: Settings, clock: Clock) -> dict[str, Any]:
    """The next card (or None) and how many purchases got each verdict."""
    verdicts = repo.list_purchase_verdicts()
    purchases = parse_purchases(r.payload for r in repo.list_records("ynab", "transaction"))
    card = next_worth_it_card(
        purchases,
        {tid: at for tid, (_, at) in verdicts.items()},
        clock.now().date(),
        min_amount=settings.worthit_min_amount,
        categories=parse_categories(settings.worthit_categories),
        delay_days=settings.worthit_delay_days,
    )
    counts = {v: sum(1 for verdict, _ in verdicts.values() if verdict == v) for v in VERDICTS}
    return {
        "card": None
        if card is None
        else {
            "transaction_id": card.transaction_id,
            "date": card.day.isoformat(),
            "amount": card.amount,
            "category": card.category,
            "days_ago": card.days_ago,
        },
        "counts": counts,
    }


def answer_purchase(
    repo: Repository, clock: Clock, transaction_id: str, verdict: str
) -> dict[str, Any]:
    """Store the verdict; raises ValueError for a bad verdict, UnknownTransaction for a bad id."""
    validate_verdict(verdict)
    known = any(r.external_id == transaction_id for r in repo.list_records("ynab", "transaction"))
    if not known:
        raise UnknownTransaction
    now = clock.now()
    repo.set_purchase_verdict(transaction_id, verdict, now)
    repo.session.commit()
    return {"transaction_id": transaction_id, "verdict": verdict, "answered_at": now.isoformat()}


@router.get("/next")
def get_next(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> dict[str, Any]:
    """The card to ask about now (`null` when none is due) and the verdict counts."""
    return build_worth_it(repo, request.app.state.settings, request.app.state.clock)


@router.post("/{transaction_id}")
def post_verdict(
    transaction_id: str,
    body: VerdictIn,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
) -> dict[str, Any]:
    """Answer `yes`, `meh` or `no`; answering again overwrites."""
    try:
        return answer_purchase(repo, request.app.state.clock, transaction_id, body.verdict)
    except UnknownTransaction:
        raise HTTPException(status_code=404, detail="unknown transaction") from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
