import re
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.sources.base import Record
from homeserver.store.repo import Repository

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 1, tzinfo=UTC)


def test_view_keeps_only_id_date_and_deleted_of_ynab_transactions(session: Session) -> None:
    sql = (ROOT / "deploy" / "grafana-view.sql").read_text()
    match = re.search(r"CREATE OR REPLACE VIEW grafana_records AS.*?;", sql, flags=re.DOTALL)
    assert match
    payload = {
        "id": "t1",
        "date": "2026-11-20",
        "amount": -340.0,
        "category_id": "c1",
        "category_name": "Eating out",
        "deleted": False,
        "splits": [{"amount": -1.0, "category_id": "c1", "category_name": "Eating out"}],
    }
    repo = Repository(session)
    repo.upsert_record(Record("ynab", "transaction", "t1", payload, NOW))
    repo.upsert_record(
        Record("ynab", "category", "m:c1", {"name": "Eating out", "balance": 5}, NOW)
    )
    session.flush()

    session.execute(text(match.group(0).replace("grafana_records", "grafana_records_test")))
    row = session.execute(
        text("SELECT payload::text FROM grafana_records_test WHERE kind = 'transaction'")
    ).scalar_one()
    category = session.execute(
        text("SELECT payload::text FROM grafana_records_test WHERE kind = 'category'")
    ).scalar_one()

    assert '"t1"' in row and "2026-11-20" in row and "deleted" in row
    for banned in ("amount", "category", "Eating out", "splits"):
        assert banned not in row
    assert "Eating out" in category  # other ynab kinds are untouched


def test_view_hides_ynab_subscription_records(session: Session) -> None:
    sql = (ROOT / "deploy" / "grafana-view.sql").read_text()
    match = re.search(r"CREATE OR REPLACE VIEW grafana_records AS.*?;", sql, flags=re.DOTALL)
    assert match
    repo = Repository(session)
    repo.upsert_record(Record("ynab", "subscription", "netflix", {"payee": "Netflix"}, NOW))
    repo.upsert_record(Record("ynab", "category", "m:c1", {"name": "Eating out"}, NOW))
    session.flush()

    session.execute(text(match.group(0).replace("grafana_records", "grafana_records_test2")))
    kinds = session.execute(text("SELECT kind FROM grafana_records_test2")).scalars().all()

    assert "subscription" not in kinds and "category" in kinds
