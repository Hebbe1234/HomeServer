from datetime import date
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.errata import MIN_GRADED, Errata, errata_line, get_errata
from homeserver.store.repo import Repository

router = APIRouter()


class KindRateOut(BaseModel):
    kind: str
    hits: int
    misses: int
    graded: int
    hit_rate: float | None
    enough_data: bool  # at least 10 graded claims: only then does it weigh in the note ranking


class WrongClaimOut(BaseModel):
    kind: str
    subject_date: date
    detail: str


class ErrataOut(BaseModel):
    """How often the hub's own soft claims came true (28 days) and the wrong ones (7 days)."""

    kinds: list[KindRateOut]
    wrong: list[WrongClaimOut]
    line: str | None = None  # the weekly review line; None when nothing was wrong


def build_errata(repo: Repository, settings: Settings, clock: Clock) -> ErrataOut:
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    result: Errata = get_errata(repo, today)
    return ErrataOut(
        kinds=[
            KindRateOut(
                kind=k.kind,
                hits=k.hits,
                misses=k.misses,
                graded=k.graded,
                hit_rate=None if k.hit_rate is None else round(k.hit_rate, 3),
                enough_data=k.graded >= MIN_GRADED,
            )
            for k in result.kinds
        ],
        wrong=[
            WrongClaimOut(kind=w.kind, subject_date=w.subject_date, detail=w.detail)
            for w in result.wrong
        ],
        line=errata_line(result.wrong),
    )


@router.get("/errata")
def errata(request: Request, repo: Annotated[Repository, Depends(get_repo)]) -> ErrataOut:
    """Per-kind hit rate of the hub's graded claims over 28 days and the wrong claims of 7 days."""
    return build_errata(repo, request.app.state.settings, request.app.state.clock)
