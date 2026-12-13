from datetime import UTC, date, datetime, timedelta

import pytest

from homeserver.obligations import (
    Close,
    Create,
    HubTask,
    Obligation,
    Snooze,
    backup_obligations,
    library_obligations,
    reconcile,
    source_failing_obligations,
)
from homeserver.queries import LoanResult, ReservationResult, SourceStatusResult

TODAY = date(2026, 12, 13)
NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


def loan(i: str, due: date) -> LoanResult:
    return LoanResult(id=i, title=f"Bog {i}", due=due, overdue=due < TODAY)


@pytest.mark.parametrize(
    ("due", "expected"),
    [
        (TODAY + timedelta(days=3), True),
        (TODAY + timedelta(days=4), False),
        (TODAY, True),
        (TODAY - timedelta(days=1), True),
    ],
)
def test_loan_due_within_three_days(due: date, expected: bool) -> None:
    result = library_obligations([loan("a", due)], [], TODAY)
    assert bool(result) is expected
    if expected:
        (o,) = result
        assert o.key == f"loan-due:a:{due.isoformat()}"
        assert o.title == "Aflever Bog a senest " + due.strftime("%d.%m.%Y")
        assert o.due == due
        assert not o.resolved


def test_reservation_ready() -> None:
    ready = ReservationResult(id="r1", title="Roman", state="ready", pickup_by=date(2026, 12, 20))
    waiting = ReservationResult(id="r2", title="Andet", state="waiting", pickup_by=None)
    result = library_obligations([], [ready, waiting], TODAY)
    assert [o.key for o in result] == ["reservation-ready:r1"]
    assert result[0].title == "Hent reservation: Roman"
    assert result[0].due == date(2026, 12, 20)


def status(name: str, success_h: float | None, error: str | None) -> SourceStatusResult:
    ok = NOW - timedelta(hours=success_h) if success_h is not None else None
    return SourceStatusResult(name, ok, error, NOW, success_h is None or success_h > 1)


@pytest.mark.parametrize(
    ("st", "present", "resolved"),
    [
        (status("s", 25, "boom"), True, False),
        (status("s", 23, "boom"), True, True),
        (status("s", None, "boom"), True, False),
        (status("s", 30, None), False, True),
        (status("s", 0.5, None), False, True),
    ],
)
def test_source_failing(st: SourceStatusResult, present: bool, resolved: bool) -> None:
    result = source_failing_obligations([st], NOW)
    assert bool(result) is present
    if not present:
        return  # no error: nothing to report, a created task is closed by reconcile
    assert result[0].key == "source-failing:s"
    assert result[0].resolved is resolved
    assert "s" in result[0].title


@pytest.mark.parametrize(
    ("age_min", "expected"),
    [(None, []), (36 * 60 + 1, False), (36 * 60, True), (60, True)],
)
def test_backup(age_min: float | None, expected: object) -> None:
    result = backup_obligations(age_min)
    if age_min is None:
        assert result == []
    else:
        assert [o.key for o in result] == ["backup-old"]
        assert result[0].resolved is expected


def ob(key: str = "k", resolved: bool = False) -> Obligation:
    return Obligation(key, "Titel", "Beskrivelse", None, resolved)


def test_create_when_unknown() -> None:
    assert reconcile([ob()], set(), []) == [Create(ob())]


def test_no_create_when_resolved_and_unknown() -> None:
    assert reconcile([ob(resolved=True)], set(), []) == []


def test_duplicate_obligation_keys_create_once() -> None:
    assert reconcile([ob(), ob()], set(), []) == [Create(ob())]


def test_close_when_resolved() -> None:
    rows = [HubTask("k", "t1", "created")]
    assert reconcile([ob(resolved=True)], {"t1"}, rows) == [Close("k", "t1")]


def test_close_when_obligation_gone() -> None:
    rows = [HubTask("k", "t1", "created")]
    assert reconcile([], {"t1"}, rows) == [Close("k", "t1")]


def test_deleted_task_is_snoozed_not_recreated() -> None:
    rows = [HubTask("k", "t1", "created")]
    assert reconcile([ob()], set(), rows) == [Snooze("k")]
    rows = [HubTask("k", "t1", "snoozed")]
    assert reconcile([ob()], set(), rows) == []


def test_closed_and_snoozed_never_recreated() -> None:
    for state in ("closed", "snoozed"):
        assert reconcile([ob()], {"t1"}, [HubTask("k", "t1", state)]) == []


def test_open_task_untouched() -> None:
    assert reconcile([ob()], {"t1"}, [HubTask("k", "t1", "created")]) == []


def test_idempotent() -> None:
    obs = [ob("a"), ob("b", resolved=True), ob("c")]
    rows = [HubTask("b", "t2", "created"), HubTask("c", "t3", "created")]
    existing = {"t2"}
    first = reconcile(obs, existing, rows)
    assert {type(a) for a in first} == {Create, Close, Snooze}
    after = []
    for a in first:
        if isinstance(a, Create):
            after.append(HubTask(a.obligation.key, "new", "created"))
            existing.add("new")
    state = {r.key: r for r in rows}
    for a in first:
        if isinstance(a, Close):
            state[a.key] = HubTask(a.key, a.todoist_task_id, "closed")
            existing.discard(a.todoist_task_id)
        elif isinstance(a, Snooze):
            state[a.key] = HubTask(a.key, state[a.key].todoist_task_id, "snoozed")
    final = [*state.values(), *after]
    assert reconcile(obs, existing, final) == []
