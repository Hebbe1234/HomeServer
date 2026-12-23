from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.sources.base import Record
from homeserver.store.repo import Repository


def test_grafana_agent_skip_view_shows_only_the_listed_columns(session: Session) -> None:
    at = datetime(2026, 12, 9, 10, 0, 2, tzinfo=UTC)
    repo = Repository(session)
    repo.upsert_record(
        Record(
            "agent_runs",
            "agent_skip",
            f"autopilot|{at.isoformat()}",
            {
                "agent": "autopilot",
                "at": at.isoformat(),
                "level": "red",
                "reason_class": "swap",
                "reason": "swap 95% with 210 MB available",  # must never reach the view
            },
            at,
        )
    )
    repo.upsert_record(Record("agent_runs", "agent_run", "autopilot|x", {"agent": "autopilot"}, at))
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_agent_skip"))
    assert set(result.keys()) == {"observed_at", "agent", "level", "reason_class"}
    assert result.all() == [(at, "autopilot", "red", "swap")]
