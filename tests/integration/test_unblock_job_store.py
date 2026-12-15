from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import httpx
import respx
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.store.models import AdminAuditRow
from homeserver.store.repo import Repository
from homeserver.unblock_job import make_unblock_job
from tests.helpers import FixedClock

ISSUES = "https://api.github.com/repos/o/r/issues"
SUNDAY = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)


@respx.mock
async def test_sunday_job_stores_one_titleless_record_and_overwrites_on_rerun(
    session: Session,
) -> None:
    session.execute(text("DELETE FROM records WHERE source = 'unblock'"))
    session.add(
        AdminAuditRow(
            at=datetime(2026, 12, 11, tzinfo=UTC),
            actor="admin",
            action="unblock-done",
            issue_number=3,
            previous_labels=[],
        )
    )
    session.flush()
    issue = {
        "number": 1,
        "title": "Very private title",
        "body": "- [ ] a\n- [ ] b",
        "state": "open",
        "created_at": "2026-12-03T00:00:00Z",
        "labels": [{"name": "needs-human"}],
    }
    respx.get(ISSUES).mock(return_value=httpx.Response(200, json=[issue]))

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    settings = Settings(
        database_url="postgresql://x/y",
        home_lat=55.68,
        home_lon=12.57,
        github_token=SecretStr("t"),
        github_repo="o/r",
    )
    job = make_unblock_job(settings, open_repo, FixedClock(SUNDAY))
    await job()
    await job()
    rows = session.execute(
        text("SELECT external_id, payload::text FROM records WHERE source = 'unblock'")
    ).all()
    assert len(rows) == 1
    assert rows[0][0] == "2026-W50"
    assert '"count": 1' in rows[0][1] and '"minutes": 10' in rows[0][1]
    assert '"oldest_days": 10' in rows[0][1] and '"closed": 1' in rows[0][1]
    assert "private" not in rows[0][1]
