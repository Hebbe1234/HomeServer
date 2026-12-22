"""Sealed evening state: the masked read and the reveal / swap / veto actions.

Before `reveal_at` (or an early reveal) a reader only gets `{label, date, reveal_at, status}`:
no title, venue, price, url or alternatives, so nothing can leak by accident. In guest mode only
the clock lifts the mask (an early reveal on a shared screen would give the surprise away).
`swap` promotes the next alternative (the first swap uses alternative 1, the second alternative
2, then 409) and `veto` drops the evening for the month; both leave the mask as it was.
"""

from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.guest_mode import current_status
from homeserver.pencil import SEALED_LABEL
from homeserver.queries import get_commute
from homeserver.sealed import REVEAL_LEAD
from homeserver.sealed_job import month_key
from homeserver.store.models import SealedEveningRow
from homeserver.store.repo import Repository

OPEN_STATUSES = ("sealed", "swapped", "revealed", "rated")
UNSEALED = ("revealed", "rated")


class SealedNotFound(Exception):
    pass


class SealedConflict(Exception):
    pass


@dataclass(frozen=True)
class SealedView:
    id: int
    label: str
    date: date
    reveal_at: datetime
    status: str
    alternatives_left: int
    event: dict[str, Any] | None = None
    alternatives: list[dict[str, Any]] | None = None
    travel_seconds: int | None = None
    rating: int | None = None


def _public(snap: dict[str, Any]) -> dict[str, Any]:
    keys = ("title", "kind", "venue", "starts_at", "ends_at", "url", "price", "reasons")
    return {k: snap.get(k) for k in keys}


def _travel_seconds(repo: Repository, settings: Settings, clock: Clock) -> int | None:
    """Drive time estimate: the usual (else latest) time of the home -> work route, the only
    route the hub measures; None until a commute was ever sampled."""
    result = get_commute(repo, settings, clock)
    if result is None:
        return None
    for d in result.directions:
        if d.direction == "home_to_work":
            return int(d.typical_now if d.typical_now is not None else d.latest.travel_seconds)
    return None


def _guest(repo: Repository, settings: Settings, clock: Clock) -> bool:
    try:
        return current_status(repo, settings, clock.now()).active
    except Exception:
        return True  # when unsure, behave as if guests are present


def _row(repo: Repository, settings: Settings, clock: Clock) -> SealedEveningRow | None:
    month = month_key(clock.now(), ZoneInfo(settings.timezone))
    return repo.session.scalars(
        select(SealedEveningRow).where(SealedEveningRow.month == month)
    ).first()


def _view(repo: Repository, settings: Settings, clock: Clock, row: SealedEveningRow) -> SealedView:
    now = clock.now()
    lifted = now >= row.reveal_at
    if not _guest(repo, settings, clock):
        lifted = lifted or row.status in UNSEALED
    masked = SealedView(
        row.id, SEALED_LABEL, row.evening, row.reveal_at, row.status, len(row.alternatives)
    )
    if not lifted:
        return masked
    return replace(
        masked,
        event=_public(row.event),
        alternatives=[_public(a) for a in row.alternatives],
        travel_seconds=_travel_seconds(repo, settings, clock),
        rating=row.rating,
    )


def get_sealed(repo: Repository, settings: Settings, clock: Clock) -> SealedView | None:
    """This month's sealed evening, masked until its reveal time; None when there is none (or
    it was vetoed)."""
    row = _row(repo, settings, clock)
    if row is None or row.status == "vetoed":
        return None
    return _view(repo, settings, clock, row)


def _open_row(repo: Repository, settings: Settings, clock: Clock, row_id: int) -> SealedEveningRow:
    row = repo.session.get(SealedEveningRow, row_id)
    if row is None:
        raise SealedNotFound(f"no sealed evening {row_id}")
    return row


def reveal_sealed(repo: Repository, settings: Settings, clock: Clock, row_id: int) -> SealedView:
    row = _open_row(repo, settings, clock, row_id)
    if row.status not in ("sealed", "swapped"):
        raise SealedConflict(f"already {row.status}")
    row.status = "revealed"
    repo.session.flush()
    return _view(repo, settings, clock, row)


def swap_sealed(repo: Repository, settings: Settings, clock: Clock, row_id: int) -> SealedView:
    row = _open_row(repo, settings, clock, row_id)
    if row.status not in OPEN_STATUSES or row.status == "rated":
        raise SealedConflict(f"cannot swap a {row.status} evening")
    if not row.alternatives:
        raise SealedConflict("no alternatives left")
    tz = ZoneInfo(settings.timezone)
    nxt, *rest = row.alternatives
    start = datetime.fromisoformat(nxt["starts_at"])
    row.event = {**nxt, "swapped": True}  # marks an owner choice: no taste effect when rated
    row.alternatives = rest
    row.evening = start.astimezone(tz).date()
    row.reveal_at = start - REVEAL_LEAD
    if row.status == "sealed":
        row.status = "swapped"
    repo.session.flush()
    return _view(repo, settings, clock, row)


def veto_sealed(repo: Repository, settings: Settings, clock: Clock, row_id: int) -> None:
    """Drop the evening; the month's row stays (as vetoed) so the job does not pick again."""
    row = _open_row(repo, settings, clock, row_id)
    if row.status == "vetoed":
        return
    if row.status == "rated":
        raise SealedConflict("already rated")
    row.status = "vetoed"
    repo.session.flush()


def rate_sealed(
    repo: Repository, settings: Settings, clock: Clock, row_id: int, rating: int
) -> SealedView:
    """Store a 1-3 rating once the evening has started; only a revealed evening can be rated,
    and only once."""
    row = _open_row(repo, settings, clock, row_id)
    if row.status == "rated":
        raise SealedConflict("already rated")
    if row.status != "revealed":
        raise SealedConflict(f"cannot rate a {row.status} evening")
    if clock.now() < datetime.fromisoformat(row.event["starts_at"]):
        raise SealedConflict("the evening has not started yet")
    row.rating = rating
    row.status = "rated"
    repo.session.flush()
    return _view(repo, settings, clock, row)
