from datetime import date
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.models import AlmanacStatusRow


def test_grafana_almanac_view_has_dates_and_no_task_ids(session: Session) -> None:
    session.add(
        AlmanacStatusRow(
            entry_key="forskud-check",
            next_date=date(2027, 12, 31),
            verified_on=date(2026, 12, 11),
            task_id="abc123",
            task_for=date(2026, 12, 11),
        )
    )
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_almanac_entry"))
    assert set(result.keys()) == {"entry_key", "next_date", "verified_on", "task_open"}
    assert result.one().task_open is True
