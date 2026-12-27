from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.models import MootSuggestionRow

NOW = datetime(2026, 12, 26, 5, 5, tzinfo=UTC)


def test_view_exposes_signal_status_and_times_only(session: Session) -> None:
    session.add(
        MootSuggestionRow(
            task_id="t-secret-1",
            title="Buy tickets for Koncert",
            signal="calendar",
            why="event 'Koncert' ended 12 Dec",
            status="closed",
            created_at=NOW,
            answered_at=NOW,
        )
    )
    session.add(
        MootSuggestionRow(
            task_id="t-secret-2",
            title="Return book",
            signal="library",
            why="no loan",
            status="open",
            created_at=NOW,
        )
    )
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_moot ORDER BY signal"))
    assert set(result.keys()) == {"created_at", "answered_at", "signal", "status"}
    assert [(r.signal, r.status) for r in result] == [("calendar", "closed"), ("library", "open")]
