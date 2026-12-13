from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from homeserver.store.models import TapTagRow
from homeserver.tap import TapError, TapRepo

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


def test_token_is_stored_hashed_and_authorizes(session: Session) -> None:
    repo = TapRepo(session)
    tag, token = repo.create_tag("Took meds", "log", None)
    row = session.scalars(select(TapTagRow)).one()
    assert token not in row.token_hash and row.token_hash != token
    assert repo.authorize(tag.id, token) is not None
    assert repo.authorize(tag.id, token + "x") is None
    assert repo.authorize(999999, token) is None


def test_disabled_tag_is_rejected(session: Session) -> None:
    repo = TapRepo(session)
    tag, token = repo.create_tag("x", "log", None)
    session.get(TapTagRow, tag.id).enabled = False  # type: ignore[union-attr]
    session.flush()
    assert repo.authorize(tag.id, token) is None


def test_repeat_within_60s_returns_same_event(session: Session) -> None:
    repo = TapRepo(session)
    tag, _ = repo.create_tag("x", "log", None)
    first, created = repo.tap(tag, NOW)
    again, created2 = repo.tap(tag, NOW + timedelta(seconds=59))
    later, created3 = repo.tap(tag, NOW + timedelta(seconds=61))
    assert created and not created2 and again.id == first.id
    assert created3 and later.id != first.id


def test_undo_hides_event_and_allows_new_tap(session: Session) -> None:
    repo = TapRepo(session)
    tag, _ = repo.create_tag("x", "log", None)
    ev, _ = repo.tap(tag, NOW)
    assert repo.undo(tag, ev.id, NOW)
    assert repo.events() == []
    again, created = repo.tap(tag, NOW + timedelta(seconds=5))
    assert created and again.id != ev.id
    other, _ = repo.create_tag("y", "log", None)
    assert not repo.undo(other, again.id, NOW)
    assert not repo.undo(tag, 999999, NOW)


def test_acked_reads_ack_events_by_key_since(session: Session) -> None:
    repo = TapRepo(session)
    tag, _ = repo.create_tag("Water plants", "ack", "plants")
    log_tag, _ = repo.create_tag("Log", "log", None)
    assert not repo.acked("plants", NOW - timedelta(days=1))
    repo.tap(log_tag, NOW)
    assert not repo.acked("plants", NOW - timedelta(days=1))
    ev, _ = repo.tap(tag, NOW)
    assert repo.acked("plants", NOW)
    assert not repo.acked("plants", NOW + timedelta(seconds=1))
    assert not repo.acked("other", NOW)
    repo.undo(tag, ev.id, NOW)
    assert not repo.acked("plants", NOW)


def test_create_validation(session: Session) -> None:
    repo = TapRepo(session)
    with pytest.raises(TapError):
        repo.create_tag(" ", "log", None)
    with pytest.raises(TapError):
        repo.create_tag("x", "ack", None)
    with pytest.raises(TapError):
        repo.create_tag("x", "bogus", None)
