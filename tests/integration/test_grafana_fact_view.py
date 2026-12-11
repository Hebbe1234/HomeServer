from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.models import FactConfirmationRow


def test_grafana_fact_view_exposes_key_and_time(session: Session) -> None:
    session.add(FactConfirmationRow(key="timezone", confirmed_at=datetime(2026, 12, 1, tzinfo=UTC)))
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_fact_confirmation"))
    assert set(result.keys()) == {"key", "confirmed_at"}
    assert result.one().key == "timezone"
