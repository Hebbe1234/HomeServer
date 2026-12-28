from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.sources.base import Record
from homeserver.store.repo import Repository


def test_grafana_dark_launch_view_has_the_listed_columns_only(session: Session) -> None:
    session.execute(text("DELETE FROM records WHERE source = 'dark_launches'"))
    payload = {
        "name": "garmin",
        "registered": False,
        "missing": ["garmin_email", "garmin_password"],
        "parked": False,
        "owner_step": "Set the login.",
        "issue": 330,
        "first_dark": "2026-11-12",
        "dark_days": 41,
        "regressed": True,
    }
    at = datetime(2026, 12, 23, 7, tzinfo=UTC)
    repo = Repository(session)
    repo.upsert_record(Record("dark_launches", "snapshot", "garmin|2026-12-23", payload, at))
    repo.upsert_record(
        Record(
            "dark_launches", "snapshot", "jellyfin|2026-12-23", {**payload, "name": "jellyfin"}, at
        )
    )
    repo.upsert_record(Record("other", "snapshot", "x|1", payload, at))
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_dark_launch WHERE name = 'garmin'"))
    assert set(result.keys()) == {
        "name",
        "observed_at",
        "dark",
        "dark_days",
        "regressed",
        "parked",
    }
    row = result.one()
    assert row.dark is True and row.dark_days == 41 and row.regressed is True
    assert row.parked is False and row.observed_at == at
    count = session.execute(text("SELECT count(*) FROM grafana_dark_launch")).scalar_one()
    assert count == 2
