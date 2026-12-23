from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.models import TasteDecisionRow

T = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def row(n: int, *, struck: bool = False, decided: datetime | None = T) -> TasteDecisionRow:
    return TasteDecisionRow(
        issue_number=n,
        title=f"Secret title {n}",
        outcome="approved" if decided else "waiting",
        themes=["money", "brief"],
        created_at=T,
        decided_at=decided,
        days_waited=2,
        owner_quote=f"Secret quote {n}",
        struck=struck,
        refreshed_at=T,
    )


def test_grafana_taste_view_has_outcome_themes_and_dates_only(session: Session) -> None:
    session.add_all([row(1), row(2, struck=True), row(3, decided=None)])
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(
        text("SELECT * FROM grafana_taste_decision ORDER BY created_at, outcome")
    )
    assert set(result.keys()) == {"outcome", "themes", "created_at", "decided_at"}
    rows = result.all()
    assert len(rows) == 2  # the struck row is left out, like in the stats
    assert {r.outcome for r in rows} == {"approved", "waiting"}
    assert all(r.themes == ["money", "brief"] for r in rows)
    flat = repr(rows)
    assert "Secret" not in flat


def test_grafana_records_hides_autopsy_titles_and_keys(session: Session) -> None:
    from homeserver.sources.base import Record
    from homeserver.store.repo import Repository

    Repository(session).upsert_record(
        Record(
            "autopsy",
            "verdict",
            "7",
            {
                "epic": 7,
                "title": "Secret epic",
                "closed": "2026-11-01",
                "label": "keep",
                "keys": [{"name": "secret_tool"}],
            },
            T,
        )
    )
    session.flush()
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    row = session.execute(
        text("SELECT payload FROM grafana_records WHERE source = 'autopsy'")
    ).one()
    assert row.payload == {"epic": 7, "closed": "2026-11-01", "label": "keep"}
