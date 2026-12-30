from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.repo import Repository


def test_grafana_parcel_view_hides_number_and_label(session: Session) -> None:
    repo = Repository(session)
    repo.add_parcel("RR123456789CN", "secret gift", datetime(2026, 12, 20, tzinfo=UTC))
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_parcel"))
    assert set(result.keys()) == {
        "status",
        "observed_at",
        "last_event_at",
        "eta",
        "delivered_at",
        "archived",
    }
    assert len(result.all()) == 1
