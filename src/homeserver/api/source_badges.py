import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import get_source_statuses
from homeserver.source_pages import Badge, BadgeRegistry
from homeserver.sources.base import SourceRegistry
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)
router = APIRouter()


class BadgeOut(BaseModel):
    id: str
    label: str
    count: int | None
    stale: bool
    error: str | None
    enabled: bool
    attention: bool = False


def _attention(badge: Badge, repo: Repository, settings: Settings, clock: Clock) -> bool:
    if badge.attention_fn is None:
        return False
    try:
        return badge.attention_fn(repo, settings, clock)
    except Exception:
        logger.exception("badge attention failed: %s", badge.id)
        return False


def _count(badge: Badge, repo: Repository, settings: Settings, clock: Clock) -> int | None:
    if badge.count_fn is None:
        return None
    try:
        return badge.count_fn(repo, settings, clock) or None
    except Exception:
        logger.exception("badge count failed: %s", badge.id)
        return None


@router.get("/sources/badges")
def list_badges(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> list[BadgeOut]:
    sources: SourceRegistry = request.app.state.registry
    clock: Clock = request.app.state.clock
    settings: Settings = request.app.state.settings
    badges: BadgeRegistry = request.app.state.badges
    statuses = {s.source: s for s in get_source_statuses(repo, clock, sources.all())}
    out: list[BadgeOut] = []
    for badge in badges.all():
        status = statuses.get(badge.id)
        if status is None and badge.sourceless:
            out.append(
                BadgeOut(
                    id=badge.id,
                    label=badge.label,
                    count=_count(badge, repo, settings, clock),
                    stale=False,
                    error=None,
                    enabled=True,
                )
            )
            continue
        if status is None:
            out.append(
                BadgeOut(
                    id=badge.id,
                    label=badge.label,
                    count=None,
                    stale=False,
                    error=None,
                    enabled=False,
                )
            )
            continue
        out.append(
            BadgeOut(
                id=badge.id,
                label=badge.label,
                count=_count(badge, repo, settings, clock),
                stale=status.stale,
                error=status.last_error,
                enabled=True,
                attention=_attention(badge, repo, settings, clock),
            )
        )
    return out
