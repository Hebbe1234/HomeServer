from datetime import UTC, datetime

from sqlalchemy.orm import Session

from homeserver.sources.base import run_source
from homeserver.sources.server.source import ServerHealthSource
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

T1 = datetime(2026, 11, 24, 10, 0, tzinfo=UTC)


async def test_runs_against_postgres(session: Session) -> None:
    repo = Repository(session)
    source = ServerHealthSource(["/"], repo.database_size, 5, 15, now=lambda: T1)
    await run_source(source, repo, FixedClock(T1))
    record = repo.latest_record("server", "metrics")
    assert record is not None
    assert record.payload["database_size_bytes"] > 0
    status = repo.get_status("server")
    assert status is not None
    assert status.last_error is None
