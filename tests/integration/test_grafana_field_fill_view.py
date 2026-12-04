from datetime import date
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.models import FieldFillRow


def test_grafana_field_fill_view_has_counts_only(session: Session) -> None:
    session.add(
        FieldFillRow(source="garmin", field="resting_hr", day=date(2026, 12, 1), filled=1, total=2)
    )
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_field_fill"))
    assert set(result.keys()) == {"source", "field", "day", "filled", "total"}
    assert result.all() == [("garmin", "resting_hr", date(2026, 12, 1), 1, 2)]
