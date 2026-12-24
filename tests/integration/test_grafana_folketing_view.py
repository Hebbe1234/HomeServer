import re
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.sources.base import Record
from homeserver.store.repo import Repository

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 20, tzinfo=UTC)


def test_view_exposes_folketing_records_and_nothing_from_unlisted_sources(
    session: Session,
) -> None:
    sql = re.sub(r"--[^\n]*", "", (ROOT / "deploy" / "grafana-view.sql").read_text())
    match = re.search(r"CREATE OR REPLACE VIEW grafana_records AS.*?;", sql, flags=re.DOTALL)
    assert match
    repo = Repository(session)
    payload = {"id": 7, "title": "Lov om elafgift", "status": "Fremsat", "matched_topics": ["bil"]}
    repo.upsert_record(Record("folketing", "bill", "7", payload, NOW))
    repo.upsert_record(Record("folketing", "stage_change", "7:12:-:x", payload, NOW))
    repo.upsert_record(Record("not_whitelisted", "bill", "1", payload, NOW))
    session.flush()

    session.execute(text(match.group(0).replace("grafana_records", "grafana_records_folketing")))
    rows = session.execute(
        text("SELECT source, kind FROM grafana_records_folketing ORDER BY kind")
    ).all()

    assert [tuple(r) for r in rows] == [("folketing", "bill"), ("folketing", "stage_change")]
