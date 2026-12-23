from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.sources.base import Record
from homeserver.store.repo import Repository

AT = datetime(2026, 12, 23, 7, 30, tzinfo=UTC)

COLUMNS = {
    "observed_at",
    "kind",
    "memory_some_avg10",
    "memory_full_avg10",
    "swap_used_pct",
    "agent_processes",
    "build_cache_bytes",
    "build_cache_reclaimable_bytes",
}


def test_grafana_squeeze_view_exposes_numbers_only(session: Session) -> None:
    session.execute(text("DELETE FROM records WHERE source = 'squeeze'"))
    repo = Repository(session)
    repo.upsert_record(
        Record(
            "squeeze",
            "pressure",
            AT.isoformat(),
            {
                "memory_some_avg10": 1.5,
                "memory_full_avg10": 0.5,
                "swap_total_bytes": 4000,
                "swap_used_bytes": 3500,
                "claude_processes": 3,
                "claude_rss_bytes": 99,
            },
            AT,
        )
    )
    repo.upsert_record(
        Record(
            "squeeze",
            "docker_ledger",
            "2026-12-23",
            {
                "build_cache_bytes": 63_500_000_000,
                "build_cache_reclaimable_bytes": 63_000_000_000,
                "containers": [{"name": "jellyfin", "mem_bytes": 1, "mem_limit_bytes": 2}],
            },
            AT,
        )
    )
    repo.upsert_record(Record("other", "pressure", "x", {"swap_total_bytes": 1}, AT))
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))

    result = session.execute(text("SELECT * FROM grafana_squeeze ORDER BY kind DESC"))
    assert set(result.keys()) == COLUMNS
    pressure, ledger = result.all()
    assert pressure.kind == "pressure"
    assert pressure.observed_at == datetime(2026, 12, 23, 7, tzinfo=UTC)
    assert (pressure.memory_some_avg10, pressure.memory_full_avg10) == (1.5, 0.5)
    assert pressure.swap_used_pct == 87.5 and pressure.agent_processes == 3
    assert ledger.kind == "ledger" and ledger.swap_used_pct is None
    assert ledger.build_cache_bytes == 63_500_000_000
    assert ledger.build_cache_reclaimable_bytes == 63_000_000_000
    dump = str(result.keys()) + str(ledger) + str(pressure)
    assert "jellyfin" not in dump


def test_swap_without_total_gives_no_percentage(session: Session) -> None:
    session.execute(text("DELETE FROM records WHERE source = 'squeeze'"))
    Repository(session).upsert_record(
        Record("squeeze", "pressure", "p", {"swap_total_bytes": 0, "swap_used_bytes": 0}, AT)
    )
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))

    row = session.execute(text("SELECT swap_used_pct FROM grafana_squeeze")).one()
    assert row.swap_used_pct is None
