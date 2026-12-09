from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.repo import Repository


def test_grafana_papercut_views_hide_note_events_and_key(session: Session) -> None:
    repo = Repository(session)
    at = datetime(2026, 12, 9, 6, tzinfo=UTC)
    repo.add_papercut("secret note", "day", "weather", "tablet", "abc", [{"card": "x"}], at)
    repo.add_filed_papercut_cluster("day/weather", 900, at)
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    cuts = session.execute(text("SELECT * FROM grafana_papercut"))
    assert set(cuts.keys()) == {"created_at", "screen", "card", "device_kind", "dismissed"}
    row = cuts.one()
    assert row.card == "weather" and row.dismissed is False
    clusters = session.execute(text("SELECT * FROM grafana_papercut_cluster"))
    assert set(clusters.keys()) == {"filed_at"}
    assert len(clusters.all()) == 1
