from pathlib import Path

from homeserver.sources.storygraph.import_csv import import_records
from homeserver.sources.storygraph.parser import parse_csv
from homeserver.store.repo import Repository

FIXTURE = Path(__file__).parent.parent / "fixtures" / "storygraph" / "export.csv"


def test_import_is_idempotent_and_marks_success(session):
    from datetime import UTC, datetime

    repo = Repository(session)
    records = parse_csv(FIXTURE.read_text(encoding="utf-8"))
    at = datetime(2026, 11, 25, tzinfo=UTC)
    assert import_records(repo, records, at) == 3
    assert import_records(repo, records, at) == 3
    assert len(repo.list_records("storygraph", "book")) == 3
    status = repo.get_status("storygraph")
    assert status is not None and status.last_success == at
