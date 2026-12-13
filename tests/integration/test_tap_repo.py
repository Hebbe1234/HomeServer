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


def test_timer_tap_stores_due_time_and_is_due_after_it_elapses(session: Session) -> None:
    repo = TapRepo(session)
    tag, _ = repo.create_tag("laundry", "timer", None, timer_minutes=55)
    event, _ = repo.tap(tag, NOW)
    assert event.due_at == NOW + timedelta(minutes=55)
    assert repo.timers_due(NOW + timedelta(minutes=54)) == []
    due = repo.timers_due(NOW + timedelta(minutes=55))
    assert [(t.label, e.id) for t, e in due] == [("laundry", event.id)]


def test_undone_timer_is_not_due(session: Session) -> None:
    repo = TapRepo(session)
    tag, _ = repo.create_tag("laundry", "timer", None, timer_minutes=5)
    event, _ = repo.tap(tag, NOW)
    repo.undo(tag, event.id, NOW)
    assert repo.timers_due(NOW + timedelta(hours=1)) == []


def test_old_elapsed_timers_drop_out_of_due(session: Session) -> None:
    repo = TapRepo(session)
    tag, _ = repo.create_tag("laundry", "timer", None, timer_minutes=5)
    repo.tap(tag, NOW)
    assert repo.timers_due(NOW + timedelta(days=2)) == []


def test_timer_needs_positive_minutes(session: Session) -> None:
    repo = TapRepo(session)
    for bad in (None, 0, -3, 24 * 60 + 1):
        with pytest.raises(TapError):
            repo.create_tag("x", "timer", None, timer_minutes=bad)


def test_log_tag_ignores_minutes_and_has_no_due(session: Session) -> None:
    repo = TapRepo(session)
    tag, _ = repo.create_tag("x", "log", None, timer_minutes=10)
    event, _ = repo.tap(tag, NOW)
    assert tag.timer_minutes is None and event.due_at is None


def test_events_since_and_set_enabled_and_rotate(session: Session) -> None:
    repo = TapRepo(session)
    tag, token = repo.create_tag("x", "log", None)
    repo.tap(tag, NOW)
    assert len(repo.events(since=NOW)) == 1
    assert repo.events(since=NOW + timedelta(seconds=1)) == []
    assert repo.set_enabled(tag.id, False) is True
    assert repo.authorize(tag.id, token) is None
    assert repo.set_enabled(999, True) is False
    new = repo.rotate(tag.id)
    assert new is not None and new != token
    repo.set_enabled(tag.id, True)
    assert repo.authorize(tag.id, token) is None
    assert repo.authorize(tag.id, new) is not None
    assert repo.rotate(999) is None
    assert [t.id for t in repo.list_tags()] == [tag.id]
