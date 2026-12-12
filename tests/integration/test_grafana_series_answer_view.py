from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.repo import Repository


def test_grafana_series_answer_view_hides_the_series(session: Session) -> None:
    Repository(session).set_series_answer("gym", "end", datetime(2026, 12, 11, tzinfo=UTC))
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_series_answer"))
    assert set(result.keys()) == {"answer", "answered_at"}
    assert result.one().answer == "end"
