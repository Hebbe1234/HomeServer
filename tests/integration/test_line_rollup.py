from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.sources.base import Record
from homeserver.sources.line.rollup import (
    HOURLY_RETENTION_DAYS,
    RAW_RETENTION_DAYS,
    p95,
    rollup_hours,
    run_rollup,
)
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 20, 3, 20, tzinfo=UTC)
OLD_HOUR = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)  # more than 7 days before NOW


def probe(repo: Repository, target: str, at: datetime, latency: float | None) -> None:
    repo.upsert_record(
        Record(
            "line",
            "probe",
            f"{target}@{at.isoformat()}",
            {
                "target": target,
                "ok": latency is not None,
                "latency_ms": latency,
                "at": at.isoformat(),
            },
            at,
        )
    )


def count(session: Session, kind: str) -> int:
    return int(
        session.execute(
            text("select count(*) from records where source='line' and kind=:k"), {"k": kind}
        ).scalar_one()
    )


def seed_old_hour(repo: Repository) -> None:
    for minute, latency in enumerate([10, 20, 30, 40, None, 100]):
        probe(repo, "https", OLD_HOUR + timedelta(minutes=minute), latency)
    probe(repo, "dns", OLD_HOUR + timedelta(minutes=1), 5.0)
    # a recent probe stays raw
    probe(repo, "https", NOW - timedelta(days=1), 12.0)


def test_p95_is_nearest_rank() -> None:
    assert p95([1.0]) == 1.0
    assert p95([float(n) for n in range(1, 101)]) == 95.0
    assert p95([]) is None


def test_rollup_numbers_match_the_raw_rows(session: Session) -> None:
    repo = Repository(session)
    seed_old_hour(repo)
    run_rollup(repo, FixedClock(NOW))
    hourly = {r.payload["target"]: r.payload for r in repo.list_records("line", "hourly")}
    assert hourly["https"] == {
        "target": "https",
        "hour": OLD_HOUR.isoformat(),
        "count": 6,
        "failures": 1,
        "median_ms": 30.0,
        "p95_ms": 100.0,
    }
    assert hourly["dns"]["count"] == 1 and hourly["dns"]["failures"] == 0
    # raw rows older than 7 days are gone, the recent one stays
    assert count(session, "probe") == 1


def test_rollup_is_idempotent(session: Session) -> None:
    repo = Repository(session)
    seed_old_hour(repo)
    run_rollup(repo, FixedClock(NOW))
    first = [(r.external_id, r.payload) for r in repo.list_records("line", "hourly")]
    run_rollup(repo, FixedClock(NOW))
    run_rollup(repo, FixedClock(NOW + timedelta(hours=5)))
    assert [(r.external_id, r.payload) for r in repo.list_records("line", "hourly")] == first
    assert count(session, "probe") == 1


def test_hourly_older_than_90_days_is_dropped(session: Session) -> None:
    repo = Repository(session)
    old = NOW - timedelta(days=HOURLY_RETENTION_DAYS + 1)
    keep = NOW - timedelta(days=HOURLY_RETENTION_DAYS - 1)
    for at in (old, keep):
        repo.upsert_record(
            Record("line", "hourly", f"https@{at.isoformat()}", {"target": "https"}, at)
        )
    run_rollup(repo, FixedClock(NOW))
    assert [r.observed_at for r in repo.list_records("line", "hourly")] == [keep]


def test_partial_hour_at_the_cutoff_is_left_raw(session: Session) -> None:
    repo = Repository(session)
    cutoff = NOW - timedelta(days=RAW_RETENTION_DAYS)  # 2026-12-13 03:20
    probe(repo, "https", cutoff - timedelta(minutes=5), 10.0)  # same hour as the cutoff
    probe(repo, "https", cutoff - timedelta(hours=2), 10.0)
    run_rollup(repo, FixedClock(NOW))
    assert count(session, "hourly") == 1
    assert count(session, "probe") == 1


def test_a_failed_run_changes_nothing(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = Repository(session)
    seed_old_hour(repo)
    session.commit()

    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(Repository, "delete_records_before", boom)
    with pytest.raises(RuntimeError):
        run_rollup(repo, FixedClock(NOW))
    session.rollback()
    assert count(session, "probe") == 8
    assert count(session, "hourly") == 0


def test_rollup_hours_skips_records_without_a_target() -> None:
    rec = Record("line", "probe", "x", {"ok": True}, OLD_HOUR)
    assert rollup_hours([rec]) == []


def test_old_download_records_are_pruned_after_a_year(session: Session) -> None:
    repo = Repository(session)
    for day, age in (("old", 400), ("new", 10)):
        at = NOW - timedelta(days=age)
        repo.upsert_record(Record("line", "download", day, {"ok": True}, at))
    run_rollup(repo, FixedClock(NOW))
    assert [r.external_id for r in repo.list_records("line", "download")] == ["new"]
