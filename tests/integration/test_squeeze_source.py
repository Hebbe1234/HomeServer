import json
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


async def test_run_stores_one_ledger_record_per_day_without_extra_fields(
    session: Session, tmp_path: Path
) -> None:
    proc = tmp_path / "proc"
    proc.mkdir()
    (proc / "meminfo").write_text("SwapTotal: 100 kB\nSwapFree: 40 kB\nMemAvailable: 9 kB\n")
    squeeze_dir = tmp_path / "sq"
    squeeze_dir.mkdir()
    (squeeze_dir / "squeeze-docker.json").write_text(
        json.dumps(
            {
                "sampled_at": "2026-12-23T03:40:00+00:00",
                "system_df": [{"type": "Images", "size_bytes": 1, "reclaimable_bytes": 1}],
                "build_cache": {"bytes": 63_500_000_000, "reclaimable_bytes": 63_000_000_000},
                "containers": [
                    {"name": "jellyfin", "mem_bytes": 100, "mem_limit_bytes": 200, "command": "/x"},
                    {"name": "/etc/passwd", "mem_bytes": 1, "mem_limit_bytes": 2},
                    {"name": "bad", "mem_bytes": "lots", "mem_limit_bytes": 2},
                ],
                "path": "/var/lib/secret",
            }
        )
    )
    repo = Repository(session)
    source = SqueezeSource(60, 180, proc_dir=proc, squeeze_dir=squeeze_dir, now=lambda: NOW)

    assert await run_source(source, repo, FixedClock(NOW))
    assert await run_source(source, repo, FixedClock(NOW))  # re-reading the same file upserts

    [row] = repo.list_records("squeeze", "docker_ledger")
    assert row.external_id == "2026-12-23"
    assert row.payload == {
        "build_cache_bytes": 63_500_000_000,
        "build_cache_reclaimable_bytes": 63_000_000_000,
        "containers": [{"name": "jellyfin", "mem_bytes": 100, "mem_limit_bytes": 200}],
    }


async def test_missing_or_malformed_ledger_file_is_ignored(
    session: Session, tmp_path: Path
) -> None:
    proc = tmp_path / "proc"
    proc.mkdir()
    squeeze_dir = tmp_path / "sq"
    squeeze_dir.mkdir()
    repo = Repository(session)
    source = SqueezeSource(60, 180, proc_dir=proc, squeeze_dir=squeeze_dir, now=lambda: NOW)

    assert await run_source(source, repo, FixedClock(NOW))
    (squeeze_dir / "squeeze-docker.json").write_text("{not json")
    assert await run_source(source, repo, FixedClock(NOW))

    assert repo.list_records("squeeze", "docker_ledger") == []
