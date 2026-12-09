from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.models import ShipSampleRow


def test_grafana_ship_view_has_counts_only(session: Session) -> None:
    session.add(
        ShipSampleRow(
            sample_date=date(2026, 12, 9),
            closed_agent=4,
            closed_human=1,
            median_merge_hours=2.5,
            median_start_hours=1.0,
            queue_length=14,
            stalled_human=2,
            avg_children=4.0,
            sampled_at=datetime(2026, 12, 9, 4, tzinfo=UTC),
        )
    )
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_ship_sample"))
    assert "sampled_at" not in set(result.keys())
    row = result.one()
    assert row.closed_agent == 4 and row.queue_length == 14
