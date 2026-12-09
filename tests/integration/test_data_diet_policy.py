from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from homeserver import data_diet_cli
from homeserver.sources.base import Record
from homeserver.store.models import DownsamplePolicyRow, RecordRow
from homeserver.store.repo import Repository
from tests.helpers import T0, FixedClock


@pytest.fixture
def open_repo(session: Session):  # type: ignore[no-untyped-def]
    @contextmanager
    def opener():  # type: ignore[no-untyped-def]
        yield Repository(session)

    return opener


def _seed(session: Session) -> None:
    repo = Repository(session)
    old = T0 - timedelta(days=200)
    for i in range(6):  # two days, three samples each, all older than 90 days
        at = old + timedelta(days=i // 3, hours=i % 3)
        repo.upsert_record(Record("weather", "obs", f"w{i}", {"t": i}, at))
    repo.upsert_record(Record("weather", "obs", "fresh", {"t": 9}, T0 - timedelta(days=1)))
    repo.upsert_record(Record("checkin", "answer", "c1", {"mood": 3}, old))
    session.flush()


def _snapshot(session: Session) -> list[tuple[object, ...]]:
    rows = session.execute(select(RecordRow.id, RecordRow.payload).order_by(RecordRow.id)).all()
    return [tuple(r) for r in rows]


def test_seeded_defaults_keep_history_forever_and_need_approval_for_the_rest(
    session: Session,
) -> None:
    rows = {r.target: r for r in session.scalars(select(DownsamplePolicyRow))}
    for keep in ("records:checkin", "records:garmin", "records:gcal"):
        assert rows[keep].rollup == "keep_forever" and rows[keep].keep_days is None
    heavy = rows["records:network"]
    assert (heavy.keep_days, heavy.rollup, heavy.approved) == (90, "daily", False)


def test_dry_run_reports_counts_and_savings_and_changes_nothing(
    session: Session,
    open_repo,  # type: ignore[no-untyped-def]
    capsys: pytest.CaptureFixture[str],
) -> None:
    _seed(session)
    before = _snapshot(session)
    policies = session.scalar(select(func.count()).select_from(DownsamplePolicyRow))

    assert data_diet_cli.main(["dry-run"], open_repo, FixedClock()) == 0
    out = capsys.readouterr().out

    weather = next(line for line in out.splitlines() if line.startswith("records:weather"))
    assert "needs approval" in weather
    assert "6" in weather.split()  # rows older than 90 days
    assert "2" in weather.split()  # collapse into two daily rows
    checkin = next(line for line in out.splitlines() if line.startswith("records:checkin"))
    assert "keep forever" in checkin and "needs approval" not in checkin
    assert "nothing was changed" in out

    assert _snapshot(session) == before
    assert session.scalar(select(func.count()).select_from(DownsamplePolicyRow)) == policies


def test_approved_policy_is_not_marked_needs_approval(
    session: Session,
    open_repo,  # type: ignore[no-untyped-def]
    capsys: pytest.CaptureFixture[str],
) -> None:
    _seed(session)
    row = session.get(DownsamplePolicyRow, "records:weather")
    assert row is not None
    row.approved = True
    row.approved_at = datetime(2026, 12, 1, tzinfo=UTC)
    session.flush()
    data_diet_cli.main(["dry-run"], open_repo, FixedClock())
    weather = next(
        line for line in capsys.readouterr().out.splitlines() if line.startswith("records:weather")
    )
    assert "needs approval" not in weather and "approved" in weather
