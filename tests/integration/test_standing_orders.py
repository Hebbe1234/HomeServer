from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from homeserver import standing_orders as so
from homeserver.core.config import Settings
from homeserver.sources.base import Record
from homeserver.store.models import HubTaskRow
from homeserver.store.repo import Repository
from homeserver.tap import TapRepo
from homeserver.tripwires import REARM_AFTER, create_tripwire

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
SETTINGS = Settings(database_url="postgresql:///x", home_lat=55.68, home_lon=12.57)
PRED = {"source": "fuel", "field": "petrol_dkk_per_liter", "comparator": "<", "threshold": 12.5}


def test_tripwires_open_only(session: Session) -> None:
    repo = Repository(session)
    open_ = create_tripwire(repo, "petrol under 12.50", PRED, False, NOW)
    cancelled = create_tripwire(repo, "cancelled", PRED, False, NOW)
    fired = create_tripwire(repo, "fired once", PRED, False, NOW)
    rearming = create_tripwire(repo, "rearming", PRED, True, NOW)
    repo.cancel_tripwire(cancelled.id, NOW)
    assert repo.fire_tripwire(fired.id, NOW, 12.0, timedelta(hours=24))
    assert repo.fire_tripwire(rearming.id, NOW, 12.0, timedelta(hours=24))
    session.flush()
    found = {p.key: p for p in so.tripwire_promises(repo, NOW, SETTINGS)}
    assert set(found) == {f"tripwire:{open_.id}", f"tripwire:{rearming.id}"}
    p = found[f"tripwire:{open_.id}"]
    assert (p.kind, p.depends_on_source, p.next_fire_at) == ("tripwire", "fuel", None)
    assert "petrol under 12.50" in p.text
    assert found[f"tripwire:{rearming.id}"].next_fire_at == NOW + REARM_AFTER


def test_cooling_off_open_only(session: Session) -> None:
    repo = Repository(session)
    waiting = repo.add_cooling_item("Headphones", 900, None, NOW, 14)
    bought = repo.add_cooling_item("Chair", 500, None, NOW, 14)
    repo.set_cooling_outcome(bought.id, "buy", NOW)
    session.flush()
    found = so.cooling_off_promises(repo, NOW, SETTINGS)
    assert [p.key for p in found] == [f"cooling-off:{waiting.id}"]
    assert found[0].next_fire_at is not None and found[0].next_fire_at.date() == waiting.decide_on
    assert "Headphones" in found[0].text and "900" in found[0].text


def test_rhythms_overdue_only(session: Session) -> None:
    repo = Repository(session)
    assert so.rhythm_promises(repo, NOW, SETTINGS) == []
    for n in range(4):
        at = NOW - timedelta(days=60 + 42 * n)
        event = {"id": f"h{n}", "summary": "Haircut", "start": at.isoformat(), "all_day": False}
        repo.upsert_record(Record("gcal", "event_history", f"h{n}@{at.isoformat()}", event, at))
    session.flush()
    found = so.rhythm_promises(repo, NOW, SETTINGS)
    assert len(found) == 1
    p = found[0]
    assert p.kind == "rhythm" and p.depends_on_source == "gcal" and "Haircut" in p.text
    assert p.next_fire_at is not None and p.next_fire_at < NOW


def test_tap_timers_running_not_undone_or_stale(session: Session) -> None:
    repo = Repository(session)
    taps = TapRepo(session)
    timer, _ = taps.create_tag("Laundry", "timer", None, 45)
    log, _ = taps.create_tag("Took meds", "log", None)
    running, _ = taps.tap(timer, NOW)
    taps.tap(log, NOW)
    undone, _ = taps.tap(timer, NOW + timedelta(minutes=5))
    taps.undo(timer, undone.id, NOW + timedelta(minutes=6))
    taps.tap(timer, NOW - timedelta(days=3))  # elapsed long ago
    session.flush()
    found = so.tap_timer_promises(repo, NOW, SETTINGS)
    assert [p.key for p in found] == [f"tap-timer:{running.id}"]
    assert found[0].next_fire_at == NOW + timedelta(minutes=45)
    assert "Laundry" in found[0].text


def test_hub_tasks_created_only(session: Session) -> None:
    repo = Repository(session)
    session.add_all(
        [
            HubTaskRow(key="loan-due:1:2026-12-30", todoist_task_id="t1", state="created"),
            HubTaskRow(key="backup-old", todoist_task_id="t2", state="closed"),
            HubTaskRow(key="source-failing:gcal", todoist_task_id="t3", state="snoozed"),
        ]
    )
    session.flush()
    found = so.hub_task_promises(repo, NOW, SETTINGS)
    assert [p.key for p in found] == ["hub-task:loan-due:1:2026-12-30"]
    assert found[0].depends_on_source == "todoist"


def test_list_promises_covers_every_registered_kind(session: Session) -> None:
    repo = Repository(session)
    create_tripwire(repo, "x", PRED, False, NOW)
    repo.add_cooling_item("Lamp", 100, None, NOW, 3)
    session.flush()
    kinds = {p.kind for p in so.list_promises(repo, NOW, SETTINGS)}
    assert kinds == {"tripwire", "cooling_off"}
    assert so.registered_kinds() == ["cooling_off", "hub_task", "rhythm", "tap_timer", "tripwire"]


@pytest.fixture
def clean_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(so, "_PROVIDERS", {})


def _p(key: str, at: datetime | None, kind: str = "k") -> so.Promise:
    return so.Promise(key, kind, key, at, None, None)


def test_sorted_by_next_fire_at_none_last(session: Session, clean_registry: None) -> None:
    so.register_provider(
        "a", lambda repo, now, settings: [_p("late", NOW + timedelta(days=2)), _p("none", None)]
    )
    so.register_provider("b", lambda repo, now, settings: [_p("soon", NOW + timedelta(hours=1))])
    got = so.list_promises(Repository(session), NOW, SETTINGS)
    assert [p.key for p in got] == ["soon", "late", "none"]


def test_raising_provider_is_an_error_entry(session: Session, clean_registry: None) -> None:
    def boom(repo: Repository, now: datetime, settings: Settings) -> list[so.Promise]:
        raise RuntimeError("secret detail")

    so.register_provider("boom", boom)
    so.register_provider("ok", lambda repo, now, settings: [_p("fine", NOW)])
    got = so.list_promises(Repository(session), NOW, SETTINGS)
    assert [p.key for p in got] == ["fine", "error:boom"]
    err = got[1]
    assert err.error and err.kind == "boom" and "RuntimeError" in err.text
    assert "secret detail" not in err.text


def test_registering_a_kind_twice_is_rejected(clean_registry: None) -> None:
    so.register_provider("a", lambda repo, now, settings: [])
    with pytest.raises(ValueError):
        so.register_provider("a", lambda repo, now, settings: [])
