from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.sources.base import Record
from homeserver.store.repo import Repository

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def test_grafana_purchase_verdict_view_has_category_but_no_transaction_details(
    session: Session,
) -> None:
    repo = Repository(session)
    payload = {"id": "t1", "date": "2026-09-01", "amount": -800.0, "category_name": "Electronics"}
    repo.upsert_record(Record("ynab", "transaction", "t1", payload, NOW))
    repo.set_purchase_verdict("t1", "yes", NOW)
    repo.set_purchase_verdict("gone", "no", NOW)
    session.flush()

    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    result = session.execute(text("SELECT * FROM grafana_purchase_verdict ORDER BY verdict"))

    assert set(result.keys()) == {"verdict", "answered_at", "category"}
    assert [(r.verdict, r.category) for r in result] == [("no", None), ("yes", "Electronics")]
