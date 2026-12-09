from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.models import PruningAnswerRow


def test_grafana_pruning_view_hides_the_issue_number(session: Session) -> None:
    session.add(
        PruningAnswerRow(
            kind="source",
            name="scrapey",
            verdict="retire",
            answered_at=datetime(2026, 12, 9, 12, tzinfo=UTC),
            issue_number=1300,
        )
    )
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_pruning_answer"))
    assert "issue_number" not in set(result.keys())
    assert result.one().verdict == "retire"
