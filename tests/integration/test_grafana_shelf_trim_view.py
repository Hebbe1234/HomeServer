from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.repo import Repository

AT = datetime(2026, 12, 11, tzinfo=UTC)


def test_view_lists_removals_with_time_and_bytes_only(session: Session) -> None:
    repo = Repository(session)
    repo.add_shelf_decision("radarr:1", "Secret Title", "remove", AT, freed_bytes=5_000_000_000)
    repo.add_shelf_decision("radarr:2", "Kept", "keep", AT)
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_shelf_trim_removal"))
    assert set(result.keys()) == {"at", "freed_bytes"}
    assert [r.freed_bytes for r in result] == [5_000_000_000]
