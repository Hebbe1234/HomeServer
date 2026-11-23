from datetime import UTC, datetime

import respx
from sqlalchemy.orm import Session

from homeserver.sources.base import run_source
from homeserver.sources.gcal.client import EVENTS_URL, TOKEN_URL
from homeserver.sources.gcal.source import SNAPSHOT_KIND, GcalSource
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

T1 = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
T2 = datetime(2026, 11, 22, 12, 15, tzinfo=UTC)


def _event(event_id: str) -> dict[str, object]:
    return {
        "id": event_id,
        "summary": f"event {event_id}",
        "start": {"date": "2026-11-23"},
        "end": {"date": "2026-11-24"},
    }


def _ids(repo: Repository) -> list[str]:
    record = repo.latest_record("gcal", SNAPSHOT_KIND)
    assert record is not None
    return [e["id"] for e in record.payload["events"]]


async def test_cancelled_event_disappears_from_latest_snapshot(session: Session) -> None:
    repo = Repository(session)
    times = iter([T1, T2])
    source = GcalSource("cid", "secret", lambda: "refresh", 15, 45, now=lambda: next(times))
    with respx.mock:
        respx.post(TOKEN_URL).respond(json={"access_token": "at"})
        respx.get(EVENTS_URL).respond(json={"items": [_event("1"), _event("2")]})
        await run_source(source, repo, FixedClock(T1))
        assert _ids(repo) == ["1", "2"]

        respx.get(EVENTS_URL).respond(json={"items": [_event("2")]})
        await run_source(source, repo, FixedClock(T2))
        assert _ids(repo) == ["2"]


async def test_no_token_is_skipped_without_error(session: Session) -> None:
    repo = Repository(session)
    source = GcalSource("cid", "secret", lambda: None, 15, 45, now=lambda: T1)
    await run_source(source, repo, FixedClock(T1))
    status = repo.get_status("gcal")
    assert status is not None
    assert status.last_error is None
    assert repo.latest_record("gcal", SNAPSHOT_KIND) is None
