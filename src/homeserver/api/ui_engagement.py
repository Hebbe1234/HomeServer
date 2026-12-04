"""GET /ui-engagement, retire/restore of cards, and the weekly engagement job.

The ranking comes from `engagement.py` over the daily UI roll-ups. Retiring a card only records
the owner's decision (and an audit row); the web app reads `retired` and hides those cards.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterator
from datetime import date, datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from pydantic import BaseModel

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.engagement import (
    GRACE,
    MIN_VIEWS,
    PROTECTED,
    WINDOW_DAYS,
    CardEngagement,
    engagement,
)
from homeserver.errata import card_hit_rates
from homeserver.sources.base import Record
from homeserver.store.db import OpenRepo
from homeserver.store.repo import Repository

router = APIRouter()
logger = logging.getLogger(__name__)
ACTOR = "web"
SOURCE = "ui_engagement"
KIND = "weekly"
CARD_PATH = Path(pattern=r"^[a-z0-9-]{1,40}$")


class CardOut(BaseModel):
    card: str
    views: int
    actions: int
    action_rate: float
    first_seen: date
    protected: bool
    dead: bool
    retired: bool
    claim_hit_rate: float | None = None  # errata; only with >= 10 graded claims


class EngagementOut(BaseModel):
    window_days: int
    min_views: int
    grace_days: int
    cards: list[CardOut]
    dead: list[str]  # dead and not yet retired, for the Admin list
    retired: list[str]  # hidden by the web app
    collapse_enabled: bool = False  # HOMESERVER_UI_COLLAPSE_ENABLED: Day screen note budget on
    note_budget: int = 3  # HOMESERVER_UI_NOTE_BUDGET


def get_repo(request: Request) -> Iterator[Repository]:
    with request.app.state.open_repo() as repo:
        yield repo


def local_today(settings: Settings, clock: Clock) -> date:
    return clock.now().astimezone(ZoneInfo(settings.timezone)).date()


def compute(repo: Repository, today: date) -> tuple[list[CardEngagement], list[str]]:
    # Read back far enough that first_seen (for the grace period) is the real first day.
    rows = repo.list_ui_event_rows(today - timedelta(days=400))
    return engagement(rows, today), repo.list_retired_ui_cards()


def body(cards: list[CardEngagement], retired: list[str]) -> EngagementOut:
    gone = set(retired)
    return EngagementOut(
        window_days=WINDOW_DAYS,
        min_views=MIN_VIEWS,
        grace_days=GRACE.days,
        cards=[CardOut(**vars(c), retired=c.card in gone) for c in cards],
        dead=[c.card for c in cards if c.dead and c.card not in gone],
        retired=sorted(gone),
    )


@router.get("/ui-engagement")
def get_ui_engagement(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> EngagementOut:
    """Per card: views and actions over 28 days, action rate, dead flag, and retired cards."""
    today = local_today(request.app.state.settings, request.app.state.clock)
    settings: Settings = request.app.state.settings
    out = body(*compute(repo, today))
    rates = card_hit_rates(repo, today)
    for card in out.cards:
        card.claim_hit_rate = rates.get(card.card)
    out.collapse_enabled = settings.ui_collapse_enabled
    out.note_budget = settings.ui_note_budget
    return out


def _audit(repo: Repository, clock: Clock, action: str, card: str) -> None:
    repo.add_audit(
        at=clock.now(), actor=ACTOR, action=action, issue_number=0, previous_labels=[card]
    )


@router.post("/ui-engagement/{card}/retire", status_code=204)
def retire_card(
    card: Annotated[str, CARD_PATH],
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
) -> Response:
    """Retire a card (idempotent); protected cards cannot be retired."""
    if card in PROTECTED:
        raise HTTPException(status_code=422, detail="protected cards cannot be retired")
    clock: Clock = request.app.state.clock
    if repo.retire_ui_card(card, clock.now()):
        _audit(repo, clock, "ui-retire", card)
    repo.session.commit()
    return Response(status_code=204)


@router.post("/ui-engagement/{card}/restore", status_code=204)
def restore_card(
    card: Annotated[str, CARD_PATH],
    request: Request,
    repo: Annotated[Repository, Depends(get_repo)],
) -> Response:
    """Bring a retired card back (idempotent)."""
    clock: Clock = request.app.state.clock
    if repo.restore_ui_card(card):
        _audit(repo, clock, "ui-restore", card)
    repo.session.commit()
    return Response(status_code=204)


def weekly_record(
    cards: list[CardEngagement], retired: list[str], today: date, at: datetime
) -> Record:
    gone = set(retired)
    return Record(
        source=SOURCE,
        kind=KIND,
        external_id=today.isoformat(),
        payload={
            "window_days": WINDOW_DAYS,
            "cards": [
                {
                    "card": c.card,
                    "views": c.views,
                    "actions": c.actions,
                    "action_rate": round(c.action_rate, 4),
                    "dead": c.dead,
                    "retired": c.card in gone,
                }
                for c in cards
            ],
            "dead": [c.card for c in cards if c.dead],
        },
        observed_at=at,
    )


def make_weekly_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    """Weekly job: store the ranking as record ui_engagement/weekly (for the review, Grafana)."""

    def run_once() -> None:
        today = local_today(settings, clock)
        with open_repo() as repo:
            cards, retired = compute(repo, today)
            repo.upsert_record(weekly_record(cards, retired, today, clock.now()))
            repo.session.commit()

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("weekly ui engagement job failed")

    return job
