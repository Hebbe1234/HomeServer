from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from homeserver.sources.base import Record, run_source
from homeserver.sources.data_diet.backup_log import BackupSample
from homeserver.sources.data_diet.source import (
    BACKUP_KIND,
    DB_SIZE_KIND,
    SOURCE_SIZE_KIND,
    DataDietSource,
)
from homeserver.store.models import RecordRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

MON = datetime(2026, 12, 7, 6, 0, tzinfo=UTC)
LATER_SAME_DAY = datetime(2026, 12, 7, 18, 0, tzinfo=UTC)
NEXT_WEEK = datetime(2026, 12, 14, 6, 0, tzinfo=UTC)
BACKUP_AT = datetime(2026, 12, 7, 3, 30, tzinfo=UTC)


def _open_repo(session: Session):  # type: ignore[no-untyped-def]
    from contextlib import contextmanager

    @contextmanager
    def open_repo():  # type: ignore[no-untyped-def]
        yield Repository(session)

    return open_repo


def _kind_count(session: Session, kind: str) -> int:
    stmt = select(func.count()).select_from(RecordRow).where(RecordRow.kind == kind)
    return session.scalar(stmt) or 0


def _source(session: Session, backups: list[BackupSample], now: datetime = MON) -> DataDietSource:
    return DataDietSource(_open_repo(session), FixedClock(now), None, 10080, 20160, lambda: backups)


async def test_one_row_per_table_and_day_and_a_rerun_replaces_it(session: Session) -> None:
    repo = Repository(session)
    repo.upsert_record(Record("weather", "obs", "a", {"t": 1}, MON))
    repo.upsert_record(Record("weather", "obs", "b", {"t": 2}, MON))
    repo.upsert_record(Record("todoist", "snap", "c", {"t": 3}, MON))
    session.flush()
    backups = [BackupSample(BACKUP_AT, 1000, 12, 50)]
    source = _source(session, backups)

    assert await run_source(source, repo, FixedClock(MON))
    tables = _kind_count(session, DB_SIZE_KIND)
    assert tables > 5
    assert _kind_count(session, SOURCE_SIZE_KIND) == 2
    assert _kind_count(session, BACKUP_KIND) == 1

    source = _source(session, backups, LATER_SAME_DAY)
    assert await run_source(source, repo, FixedClock(LATER_SAME_DAY))
    assert _kind_count(session, DB_SIZE_KIND) == tables
    assert _kind_count(session, BACKUP_KIND) == 1

    source = _source(session, backups, NEXT_WEEK)
    assert await run_source(source, repo, FixedClock(NEXT_WEEK))
    assert _kind_count(session, DB_SIZE_KIND) == 2 * tables


async def test_payloads_are_counts_and_bytes_only(session: Session) -> None:
    repo = Repository(session)
    repo.upsert_record(Record("weather", "obs", "a", {"secret": "text"}, MON))
    session.flush()
    await run_source(
        _source(session, [BackupSample(BACKUP_AT, 1000, 12, None)]), repo, FixedClock(MON)
    )

    rec = repo.latest_record("data_diet", DB_SIZE_KIND)
    assert rec is not None
    assert set(rec.payload) == {
        "table",
        "source",
        "total_bytes",
        "table_bytes",
        "index_bytes",
        "live_rows",
        "dead_rows",
        "day",
    }
    assert (
        rec.payload["total_bytes"] >= rec.payload["table_bytes"] > 0
        or rec.payload["total_bytes"] > 0
    )
    by_source = repo.latest_record("data_diet", SOURCE_SIZE_KIND)
    assert by_source is not None
    assert by_source.payload["rows"] == 1 and by_source.payload["payload_bytes"] > 0
    backup = repo.latest_record("data_diet", BACKUP_KIND)
    assert backup is not None
    assert backup.payload == {"dump_bytes": 1000, "seconds": 12, "archive_bytes": None}
    assert backup.observed_at == BACKUP_AT


async def test_missing_backup_log_is_not_an_error(session: Session, tmp_path) -> None:  # type: ignore[no-untyped-def]
    repo = Repository(session)
    source = DataDietSource(
        _open_repo(session), FixedClock(MON), str(tmp_path / "missing"), 10080, 20160
    )
    assert await run_source(source, repo, FixedClock(MON))
    assert _kind_count(session, BACKUP_KIND) == 0
    status = repo.get_status("data_diet")
    assert status is not None and status.last_error is None
