from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.pencil import SEALED_LABEL
from homeserver.pencilled import get_pencilled
from homeserver.sealed_job import run_sealed
from homeserver.sources.base import Record
from homeserver.store.models import SealedEveningRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 2, 8, 0, tzinfo=UTC)  # day 2 of the month


def _whats_on(session: Session, title: str, start: datetime, kind: str = "film") -> None:
    payload = {
        "kind": kind,
        "title": title,
        "venue": "Biffen",
        "start": start.isoformat(),
        "end": (start + timedelta(hours=2)).isoformat(),
        "url": None,
        "provider": "test",
    }
    Repository(session).upsert_record(
        Record("whats_on", "event", f"{title}-{start.isoformat()}", payload, NOW)
    )
    session.flush()


def _count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(SealedEveningRow)) or 0


def test_job_stores_one_row_per_month_and_pencils_hidden_block(session: Session) -> None:
    session.query(SealedEveningRow).delete()
    session.flush()
    _whats_on(session, "Secret Film", datetime(2026, 12, 9, 18, 0, tzinfo=UTC))  # 19:00 local
    _whats_on(session, "Backup Gig", datetime(2026, 12, 10, 18, 0, tzinfo=UTC), "concert")
    repo = Repository(session)
    clock = FixedClock(NOW)
    settings = Settings(database_url="postgresql://x/y", home_lat=55.68, home_lon=12.57)

    assert run_sealed(repo, settings, clock) is True
    assert run_sealed(repo, settings, clock) is False
    assert _count(session) == 1
    row = session.scalars(select(SealedEveningRow)).one()
    assert row.status == "sealed"
    assert row.month == "2026-12"
    assert row.reveal_at == datetime.fromisoformat(row.event["starts_at"]) - timedelta(hours=2)
    assert len(row.alternatives) == 1

    blocks = get_pencilled(repo, settings, clock)
    sealed = [b for b in blocks if b.task_id.startswith("sealed-")]
    assert [b.title for b in sealed] == [SEALED_LABEL]
    assert "Secret" not in repr(sealed) and "Backup" not in repr(sealed)


def test_no_candidates_makes_no_row_and_no_block(session: Session) -> None:
    session.query(SealedEveningRow).delete()
    session.flush()
    repo = Repository(session)
    clock = FixedClock(NOW)
    assert (
        run_sealed(
            repo, Settings(database_url="postgresql://x/y", home_lat=55.68, home_lon=12.57), clock
        )
        is False
    )
    assert _count(session) == 0
    assert (
        get_pencilled(
            repo, Settings(database_url="postgresql://x/y", home_lat=55.68, home_lon=12.57), clock
        )
        == []
    )


def test_after_day_three_does_nothing(session: Session) -> None:
    session.query(SealedEveningRow).delete()
    session.flush()
    _whats_on(session, "Late Film", datetime(2026, 12, 12, 18, 0, tzinfo=UTC))
    clock = FixedClock(datetime(2026, 12, 4, 8, 0, tzinfo=UTC))
    assert (
        run_sealed(
            Repository(session),
            Settings(database_url="postgresql://x/y", home_lat=55.68, home_lon=12.57),
            clock,
        )
        is False
    )
    assert _count(session) == 0


def test_rated_evenings_nudge_the_next_pick_towards_the_liked_kind(session: Session) -> None:
    session.query(SealedEveningRow).delete()
    for month, rating in (("2026-10", 3), ("2026-11", 3)):
        session.add(
            SealedEveningRow(
                month=month,
                event={"kind": "concert", "title": "Old gig", "swapped": False},
                evening=datetime(2026, 10, 1, tzinfo=UTC).date(),
                reveal_at=NOW,
                status="rated",
                alternatives=[],
                rating=rating,
                created_at=NOW,
            )
        )
    session.flush()
    _whats_on(session, "A Film", datetime(2026, 12, 9, 18, 0, tzinfo=UTC))
    _whats_on(session, "A Gig", datetime(2026, 12, 10, 18, 0, tzinfo=UTC), "concert")
    repo = Repository(session)
    settings = Settings(database_url="postgresql://x/y", home_lat=55.68, home_lon=12.57)

    assert run_sealed(repo, settings, FixedClock(NOW)) is True
    row = session.scalars(select(SealedEveningRow).where(SealedEveningRow.month == "2026-12")).one()
    assert row.event["title"] == "A Gig"
