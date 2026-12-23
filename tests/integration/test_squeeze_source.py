from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from homeserver.sources.base import run_source
from homeserver.sources.squeeze.source import SqueezeSource
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 23, 10, 0, tzinfo=UTC)


async def test_run_stores_one_pressure_record_even_without_psi(
    session: Session, tmp_path: Path
) -> None:
    (tmp_path / "meminfo").write_text("SwapTotal: 100 kB\nSwapFree: 40 kB\nMemAvailable: 9 kB\n")
    repo = Repository(session)
    source = SqueezeSource(60, 180, proc_dir=tmp_path, now=lambda: NOW)

    assert await run_source(source, repo, FixedClock(NOW))

    [row] = repo.list_records("squeeze", "pressure")
    assert row.external_id == NOW.isoformat()
    assert row.payload["memory_some_avg10"] is None
    assert row.payload["swap_used_bytes"] == 60 * 1024
