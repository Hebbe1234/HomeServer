"""NFC tap tags (#1464): a tag URL carries a long random token; a tap logs or acks.

Only the SHA-256 of the token is stored. A repeat tap within `DEDUPE_WINDOW` returns the same
event.
"""

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from homeserver.store.models import TapEventRow, TapTagRow

DEDUPE_WINDOW = timedelta(seconds=60)
KINDS = ("log", "ack", "timer")
MAX_TIMER_MINUTES = 24 * 60
DUE_WINDOW = timedelta(hours=24)  # how long an elapsed timer stays in `timers_due`


class TapError(ValueError):
    """A readable reason a tag could not be created."""


@dataclass(frozen=True)
class TapTag:
    id: int
    label: str
    action_kind: str
    ack_key: str | None
    enabled: bool
    timer_minutes: int | None = None


@dataclass(frozen=True)
class TapEvent:
    id: int
    tag_id: int
    at: datetime
    undone_at: datetime | None
    due_at: datetime | None = None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_matches(presented: str, stored_hash: str) -> bool:
    """Constant-time comparison of the presented token against the stored hash."""
    return hmac.compare_digest(hash_token(presented).encode(), stored_hash.encode())


def _tag(row: TapTagRow) -> TapTag:
    return TapTag(row.id, row.label, row.action_kind, row.ack_key, row.enabled, row.timer_minutes)


def _event(row: TapEventRow) -> TapEvent:
    return TapEvent(row.id, row.tag_id, row.at, row.undone_at, row.due_at)


class TapRepo:
    def __init__(self, session: Session) -> None:
        self._s = session

    def create_tag(
        self,
        label: str,
        action_kind: str,
        ack_key: str | None,
        timer_minutes: int | None = None,
    ) -> tuple[TapTag, str]:
        """Create a tag; returns it with its token, which exists nowhere else afterwards."""
        label = label.strip()
        if not label:
            raise TapError("a tag needs a label")
        if action_kind not in KINDS:
            raise TapError(f"action must be one of {', '.join(KINDS)}")
        key = (ack_key or "").strip() or None
        if action_kind == "ack" and key is None:
            raise TapError("an ack tag needs an ack key")
        if action_kind != "ack":
            key = None
        minutes: int | None = None
        if action_kind == "timer":
            if timer_minutes is None or not 0 < timer_minutes <= MAX_TIMER_MINUTES:
                raise TapError(f"a timer tag needs 1-{MAX_TIMER_MINUTES} minutes")
            minutes = timer_minutes
        token = new_token()
        row = TapTagRow(
            label=label,
            action_kind=action_kind,
            ack_key=key,
            timer_minutes=minutes,
            token_hash=hash_token(token),
        )
        self._s.add(row)
        self._s.flush()
        return _tag(row), token

    def authorize(self, tag_id: int, token: str) -> TapTag | None:
        """The enabled tag when the token is right; None for unknown, disabled or wrong."""
        row = self._s.get(TapTagRow, tag_id)
        # Always hash and compare, so an unknown tag costs the same as a wrong token.
        stored = row.token_hash if row is not None else "0" * 64
        ok = token_matches(token, stored)
        if row is None or not ok or not row.enabled:
            return None
        return _tag(row)

    def tap(self, tag: TapTag, now: datetime) -> tuple[TapEvent, bool]:
        """Record a tap; (event, created). A repeat within 60 s returns the earlier event."""
        recent = self._s.scalars(
            select(TapEventRow)
            .where(
                TapEventRow.tag_id == tag.id,
                TapEventRow.undone_at.is_(None),
                TapEventRow.at > now - DEDUPE_WINDOW,
            )
            .order_by(TapEventRow.at.desc(), TapEventRow.id.desc())
            .limit(1)
        ).first()
        if recent is not None:
            return _event(recent), False
        due = now + timedelta(minutes=tag.timer_minutes) if tag.timer_minutes else None
        row = TapEventRow(tag_id=tag.id, at=now, due_at=due)
        self._s.add(row)
        self._s.flush()
        return _event(row), True

    def undo(self, tag: TapTag, event_id: int, now: datetime) -> bool:
        """Hide an event of this tag; False when it is not this tag's event."""
        row = self._s.get(TapEventRow, event_id)
        if row is None or row.tag_id != tag.id:
            return False
        if row.undone_at is None:
            row.undone_at = now
            self._s.flush()
        return True

    def events(
        self, tag_id: int | None = None, limit: int = 50, since: datetime | None = None
    ) -> list[tuple[TapTag, TapEvent]]:
        """Not-undone events (at or after `since`), newest first, with their tag."""
        stmt = (
            select(TapTagRow, TapEventRow)
            .join(TapEventRow, TapEventRow.tag_id == TapTagRow.id)
            .where(TapEventRow.undone_at.is_(None))
            .order_by(TapEventRow.at.desc(), TapEventRow.id.desc())
            .limit(limit)
        )
        if tag_id is not None:
            stmt = stmt.where(TapTagRow.id == tag_id)
        if since is not None:
            stmt = stmt.where(TapEventRow.at >= since)
        return [(_tag(t), _event(e)) for t, e in self._s.execute(stmt).all()]

    def acked(self, key: str, since: datetime) -> bool:
        """True when an ack tag for `key` was tapped at or after `since` (and not undone)."""
        return (
            self._s.scalars(
                select(TapEventRow.id)
                .join(TapTagRow, TapEventRow.tag_id == TapTagRow.id)
                .where(
                    TapTagRow.action_kind == "ack",
                    TapTagRow.ack_key == key,
                    TapEventRow.undone_at.is_(None),
                    TapEventRow.at >= since,
                )
                .limit(1)
            ).first()
            is not None
        )

    def timers_due(self, now: datetime) -> list[tuple[TapTag, TapEvent]]:
        """Not-undone timers that have elapsed (within the last 24 h), earliest due first."""
        stmt = (
            select(TapTagRow, TapEventRow)
            .join(TapEventRow, TapEventRow.tag_id == TapTagRow.id)
            .where(
                TapEventRow.undone_at.is_(None),
                TapEventRow.due_at.is_not(None),
                TapEventRow.due_at <= now,
                TapEventRow.due_at > now - DUE_WINDOW,
            )
            .order_by(TapEventRow.due_at, TapEventRow.id)
        )
        return [(_tag(t), _event(e)) for t, e in self._s.execute(stmt).all()]

    def list_tags(self) -> list[TapTag]:
        rows = self._s.scalars(select(TapTagRow).order_by(TapTagRow.id)).all()
        return [_tag(r) for r in rows]

    def set_enabled(self, tag_id: int, enabled: bool) -> bool:
        row = self._s.get(TapTagRow, tag_id)
        if row is None:
            return False
        row.enabled = enabled
        self._s.flush()
        return True

    def rotate(self, tag_id: int) -> str | None:
        """Give the tag a new token (the old one stops working); None for an unknown tag."""
        row = self._s.get(TapTagRow, tag_id)
        if row is None:
            return None
        token = new_token()
        row.token_hash = hash_token(token)
        self._s.flush()
        return token
