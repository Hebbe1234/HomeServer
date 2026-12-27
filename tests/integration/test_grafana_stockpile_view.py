from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.models import StockpileAddRow

AT = datetime(2027, 1, 7, 9, tzinfo=UTC)


def test_view_lists_adds_with_status_and_size_but_no_titles_or_ids(session: Session) -> None:
    session.add(
        StockpileAddRow(
            batch="2027-01-07",
            tmdb_id=101,
            radarr_id=7,
            title="Secret Title",
            size_gb=5.0,
            status="undone",
            added_at=AT,
            resolved_at=AT,
        )
    )
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_stockpile"))
    assert set(result.keys()) == {"observed_at", "status", "size_gb", "resolved_at"}
    rows = result.fetchall()
    assert [(r.status, r.size_gb) for r in rows] == [("undone", 5.0)]
