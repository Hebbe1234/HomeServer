from datetime import UTC, datetime

import respx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from homeserver.sources.base import run_source
from homeserver.sources.inflation.client import DATA_URL
from homeserver.sources.inflation.source import InflationSource
from homeserver.store.models import RecordRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

BODY = {
    "dataset": {
        "dimension": {
            "id": ["VAREGR", "ENHED", "Tid"],
            "size": [1, 2, 2],
            "VAREGR": {"category": {"index": {"01": 0}, "label": {"01": "Food"}}},
            "ENHED": {"category": {"index": {"100": 0, "300": 1}}},
            "Tid": {"category": {"index": {"2026M09": 0, "2026M10": 1}}},
        },
        "value": [110.5, 111.0, 2.1, 2.4],
    }
}


def _count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(RecordRow)) or 0


async def test_run_is_idempotent(session: Session) -> None:
    repo = Repository(session)
    source = InflationSource({"Food": "01"}, 1440, 4320)
    with respx.mock:
        respx.post(DATA_URL).respond(json=BODY)
        await run_source(source, repo, FixedClock(datetime(2026, 11, 12, tzinfo=UTC)))
        await run_source(source, repo, FixedClock(datetime(2026, 11, 13, tzinfo=UTC)))
    assert _count(session) == 2


async def test_unmapped_stores_nothing_and_does_not_fail(session: Session) -> None:
    repo = Repository(session)
    await run_source(
        InflationSource({}, 1440, 4320), repo, FixedClock(datetime(2026, 11, 12, tzinfo=UTC))
    )
    assert _count(session) == 0
    status = repo.get_status("inflation")
    assert status is not None and status.last_error is None
