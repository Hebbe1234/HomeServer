from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from homeserver.api.films import get_repo
from homeserver.cooling_off import AlreadyDecided, is_due
from homeserver.cooling_off_card import decision_card
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.repo import CoolingItem, Repository

router = APIRouter(prefix="/cooling-off")


class WishIn(BaseModel):
    name: str
    price: int
    link: str | None = None


def item_out(item: CoolingItem, today: date) -> dict[str, Any]:
    return {
        "id": item.id,
        "name": item.name,
        "price": item.price_dkk,
        "link": item.link,
        "added_at": item.added_at.isoformat(),
        "decide_on": item.decide_on.isoformat(),
        "due": is_due(item.decide_on, item.outcome, today),
        "outcome": item.outcome,
        "decided_at": item.decided_at.isoformat() if item.decided_at else None,
        "snoozed_count": item.snoozed_count,
    }


def add_wish(repo: Repository, settings: Settings, clock: Clock, body: WishIn) -> dict[str, Any]:
    """Shared by REST and MCP; raises ValueError on invalid input."""
    now = clock.now()
    item = repo.add_cooling_item(body.name, body.price, body.link, now, settings.cooling_off_days)
    repo.session.commit()
    return item_out(item, now.date())


def _open_out(
    repo: Repository, settings: Settings, clock: Clock, item: CoolingItem
) -> dict[str, Any]:
    out = item_out(item, clock.now().date())
    if out["due"]:
        out["card"] = decision_card(repo, settings, clock, item)
    return out


def build_wishes_out(repo: Repository, settings: Settings, clock: Clock) -> dict[str, Any]:
    today = clock.now().date()
    items = repo.list_cooling_items()
    return {
        "cooling_off_days": settings.cooling_off_days,
        "saved_total": repo.cooling_saved(),
        "open": [_open_out(repo, settings, clock, i) for i in items if i.outcome is None],
        "decided": [
            item_out(i, today)
            for i in sorted(
                (i for i in items if i.outcome is not None),
                key=lambda i: (i.decided_at, i.id),
                reverse=True,
            )
        ],
    }


class AnswerIn(BaseModel):
    answer: str


class UnknownWish(Exception):
    pass


def answer_wish(
    repo: Repository, settings: Settings, clock: Clock, item_id: int, answer: str
) -> dict[str, Any]:
    """Shared by REST and MCP; raises UnknownWish, AlreadyDecided or ValueError."""
    now = clock.now()
    item = repo.answer_cooling_item(item_id, answer, now, settings.cooling_off_days)
    if item is None:
        raise UnknownWish
    repo.session.commit()
    return item_out(item, now.date())


@router.post("/{item_id}/answer")
def post_answer(
    item_id: int,
    body: AnswerIn,
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
) -> dict[str, Any]:
    """Answer a wish: `buy`, `drop` or `wait` (pushes the decision day out another period)."""
    try:
        return answer_wish(
            repo, request.app.state.settings, request.app.state.clock, item_id, body.answer
        )
    except UnknownWish:
        raise HTTPException(status_code=404, detail="unknown wish") from None
    except AlreadyDecided:
        raise HTTPException(status_code=409, detail="already decided") from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.post("", status_code=201)
def post_wish(
    body: WishIn, request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> dict[str, Any]:
    try:
        return add_wish(repo, request.app.state.settings, request.app.state.clock, body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.get("")
def list_wishes(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> dict[str, Any]:
    """Open items (with a `due` flag) and decided ones, newest decision first."""
    return build_wishes_out(repo, request.app.state.settings, request.app.state.clock)
