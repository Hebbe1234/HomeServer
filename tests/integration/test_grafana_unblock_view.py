from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.sources.base import Record
from homeserver.store.repo import Repository


def test_grafana_records_exposes_the_unblock_weekly_record(session: Session) -> None:
    session.execute(text("DELETE FROM records WHERE source = 'unblock'"))
    payload = {"count": 3, "minutes": 25, "oldest_days": 9, "closed": 1}
    Repository(session).upsert_record(
        Record("unblock", "weekly", "2026-W50", payload, datetime(2026, 12, 13, 8, tzinfo=UTC))
    )
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    row = session.execute(
        text(
            "SELECT (payload->>'count')::int AS items, (payload->>'minutes')::int AS minutes "
            "FROM grafana_records WHERE source = 'unblock' AND kind = 'weekly'"
        )
    ).one()
    assert (row.items, row.minutes) == (3, 25)
