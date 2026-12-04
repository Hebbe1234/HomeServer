from datetime import date
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.models import NoveltySnapshotRow


def test_grafana_novelty_view_has_the_weekly_numbers_only(session: Session) -> None:
    session.add(
        NoveltySnapshotRow(
            week_start=date(2026, 11, 30), domain="films", index=0.25, new=1, distinct=4
        )
    )
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_novelty_snapshot"))
    assert set(result.keys()) == {"week_start", "domain", "index", "new", "distinct"}
    assert result.all() == [(date(2026, 11, 30), "films", 0.25, 1, 4)]
