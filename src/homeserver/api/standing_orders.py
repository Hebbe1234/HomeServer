from collections.abc import Sequence
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.sources.base import Source
from homeserver.standing_orders_check import READ_PROVIDERS, current_standing_orders
from homeserver.store.repo import Repository

router = APIRouter()


class StandingOrderOut(BaseModel):
    key: str
    text: str
    link: str | None
    next_fire_at: datetime | None
    depends_on_source: str | None
    verdict: str
    since: datetime
    checked_at: datetime


class StandingOrderGroupOut(BaseModel):
    kind: str
    promises: list[StandingOrderOut]


class StandingOrdersOut(BaseModel):
    groups: list[StandingOrderGroupOut]
    not_armed: int


def build_standing_orders_out(
    repo: Repository, settings: Settings, clock: Clock, sources: Sequence[Source]
) -> StandingOrdersOut:
    """The /standing-orders payload, evaluated now; the MCP tool serves the same."""
    groups: dict[str, list[StandingOrderOut]] = {}
    for o in current_standing_orders(repo, settings, clock, sources, READ_PROVIDERS):
        groups.setdefault(o.kind, []).append(
            StandingOrderOut(
                key=o.key,
                text=o.text,
                link=o.link,
                next_fire_at=o.next_fire_at,
                depends_on_source=o.depends_on_source,
                verdict=o.verdict,
                since=o.since,
                checked_at=o.checked_at,
            )
        )
    return StandingOrdersOut(
        groups=[StandingOrderGroupOut(kind=k, promises=v) for k, v in groups.items()],
        not_armed=sum(p.verdict != "armed" for v in groups.values() for p in v),
    )


@router.get("/standing-orders")
def get_standing_orders(
    request: Request, repo: Annotated[Repository, Depends(get_repo)]
) -> StandingOrdersOut:
    state = request.app.state
    return build_standing_orders_out(repo, state.settings, state.clock, state.registry.all())
