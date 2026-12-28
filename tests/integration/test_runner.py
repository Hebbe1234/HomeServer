import logging
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from homeserver.core.clock import Clock
from homeserver.sources.base import Record, run_source
from homeserver.store.models import RecordRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

T0 = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


class FakeSource:
    name = "fake"
    interval_minutes = 5
    max_age_minutes = 15

    def __init__(self, records: list[Record], error: Exception | None = None) -> None:
        self._records = records
        self._error = error

    async def fetch(self) -> list[Record]:
        records = list(self._records)  # built before the failure, as in a partial fetch
        if self._error is not None:
            raise self._error
        return records


def rec(external_id: str, temp: int) -> Record:
    return Record("fake", "current", external_id, {"temp": temp}, T0)


def count(session: Session) -> int:
    stmt = select(func.count()).select_from(RecordRow).where(RecordRow.source == "fake")
    return session.scalar(stmt) or 0


async def test_run_source_stores_records_and_marks_success(session: Session) -> None:
    clock: Clock = FixedClock(T0)
    await run_source(FakeSource([rec("a", 1), rec("b", 2)]), Repository(session), clock)

    assert count(session) == 2
    status = Repository(session).get_status("fake")
    assert status is not None
    assert status.last_success == T0
    assert status.last_error is None
    assert status.last_attempt == T0


async def test_run_source_records_error_and_does_not_raise(session: Session) -> None:
    await run_source(FakeSource([], RuntimeError("boom")), Repository(session), FixedClock(T0))

    status = Repository(session).get_status("fake")
    assert status is not None
    assert status.last_error == "boom"
    assert status.last_success is None
    assert status.last_attempt == T0


async def test_failed_run_keeps_previously_stored_records(session: Session) -> None:
    repo = Repository(session)
    await run_source(FakeSource([rec("a", 1)]), repo, FixedClock(T0))

    later = T0 + timedelta(minutes=5)
    await run_source(FakeSource([rec("a", 99)], RuntimeError("boom")), repo, FixedClock(later))

    stored = repo.latest_record("fake", "current")
    assert stored is not None
    assert stored.payload == {"temp": 1}
    status = repo.get_status("fake")
    assert status is not None
    assert status.last_success == T0
    assert status.last_error == "boom"
    assert status.last_attempt == later


async def test_same_observation_twice_keeps_one_row_and_latest_payload(session: Session) -> None:
    repo = Repository(session)
    await run_source(FakeSource([rec("a", 1)]), repo, FixedClock(T0))
    await run_source(FakeSource([rec("a", 2)]), repo, FixedClock(T0 + timedelta(minutes=5)))

    assert count(session) == 1
    stored = repo.latest_record("fake", "current")
    assert stored is not None
    assert stored.payload == {"temp": 2}
    status = repo.get_status("fake")
    assert status is not None
    assert status.last_success == T0 + timedelta(minutes=5)


async def test_partial_failure_stores_nothing(session: Session) -> None:
    class BadPayload(FakeSource):
        async def fetch(self) -> list[Record]:
            # the second record cannot be stored (non-serialisable payload)
            return [rec("a", 1), Record("fake", "current", "b", {"x": object()}, T0)]

    await run_source(BadPayload([]), Repository(session), FixedClock(T0))

    assert count(session) == 0
    status = Repository(session).get_status("fake")
    assert status is not None
    assert status.last_error
    assert status.last_success is None


async def test_successful_run_logs_info_line(
    session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="homeserver.sources.base"):
        await run_source(
            FakeSource([rec("a", 1), rec("b", 2)]), Repository(session), FixedClock(T0)
        )

    infos = [r for r in caplog.records if r.levelno == logging.INFO]
    assert any("fake" in r.getMessage() and "2" in r.getMessage() for r in infos)


async def test_run_source_lets_a_list_source_prune_in_the_same_run(session: Session) -> None:
    repo = Repository(session)
    repo.upsert_record(rec("gone", 1))
    source = FakeSource(records=[rec("kept", 2)])
    source.prune = lambda r, new: r.delete_records_except(  # type: ignore[attr-defined]
        new[0].source, new[0].kind, {n.external_id for n in new}
    )
    assert await run_source(source, repo, FixedClock(datetime(2026, 1, 1, tzinfo=UTC)))
    assert [r.external_id for r in repo.list_records(rec("x", 0).source, rec("x", 0).kind)] == [
        "kept"
    ]


async def test_run_source_reports_partial_error_but_keeps_success(session: Session) -> None:
    source = FakeSource([rec("a", 1)])
    source.partial_error = "adapter x: down"  # type: ignore[attr-defined]
    await run_source(source, Repository(session), FixedClock(T0))

    assert count(session) == 1
    status = Repository(session).get_status("fake")
    assert status is not None
    assert status.last_success == T0
    assert status.last_error == "adapter x: down"


async def test_run_source_logs_a_run_row_on_success_and_on_failure(session: Session) -> None:
    from homeserver.store.models import SourceRunRow

    repo = Repository(session)
    await run_source(FakeSource([rec("a", 1), rec("b", 2)]), repo, FixedClock(T0))
    later = T0 + timedelta(minutes=5)
    await run_source(FakeSource([], RuntimeError("boom")), repo, FixedClock(later))

    rows = list(session.scalars(select(SourceRunRow).order_by(SourceRunRow.started_at)))
    assert [(r.source, r.ok, r.records, r.error) for r in rows] == [
        ("fake", True, 2, None),
        ("fake", False, 0, "boom"),
    ]
    assert [r.started_at for r in rows] == [T0, later]


async def test_run_log_failure_never_breaks_the_run(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy.exc import SQLAlchemyError

    from homeserver.store import repo as repo_module

    def boom(*args: object, **kwargs: object) -> None:
        raise SQLAlchemyError("log table gone")

    monkeypatch.setattr(repo_module.SourceRunRow, "__init__", boom)
    repo = Repository(session)
    assert await run_source(FakeSource([rec("a", 1)]), repo, FixedClock(T0)) is True

    assert count(session) == 1
    status = repo.get_status("fake")
    assert status is not None and status.last_success == T0


def test_prune_runs_deletes_only_old_rows(session: Session) -> None:
    repo = Repository(session)
    repo.add_run("fake", T0 - timedelta(days=500), True, 1, None)
    repo.add_run("fake", T0, True, 1, None)
    assert repo.prune_runs(T0 - timedelta(days=400)) == 1
    assert len(repo.list_runs("fake", T0 - timedelta(days=1))) == 1
