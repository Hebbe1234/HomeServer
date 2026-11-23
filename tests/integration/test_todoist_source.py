from datetime import UTC, datetime

import respx
from sqlalchemy.orm import Session

from homeserver.sources.base import run_source
from homeserver.sources.todoist.source import TodoistSource
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

URL = "https://api.todoist.com/api/v1/tasks"
T1 = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
T2 = datetime(2026, 11, 22, 12, 15, tzinfo=UTC)


def _task(task_id: str) -> dict[str, object]:
    return {"id": task_id, "content": f"task {task_id}", "priority": 1, "project_id": "p"}


def _ids(repo: Repository) -> list[str]:
    record = repo.latest_record("todoist", "task_snapshot")
    assert record is not None
    return [t["id"] for t in record.payload["tasks"]]


async def test_removed_task_disappears_from_latest_snapshot(session: Session) -> None:
    repo = Repository(session)
    times = iter([T1, T2])
    source = TodoistSource("tok", 15, 45, now=lambda: next(times))
    with respx.mock:
        respx.get(URL).respond(json={"results": [_task("1"), _task("2")]})
        await run_source(source, repo, FixedClock(T1))
        assert _ids(repo) == ["1", "2"]

        respx.get(URL).respond(json={"results": [_task("2")]})
        await run_source(source, repo, FixedClock(T2))
        assert _ids(repo) == ["2"]


async def test_failure_keeps_old_data_and_records_error(session: Session) -> None:
    repo = Repository(session)
    source = TodoistSource("tok", 15, 45, now=lambda: T1)
    with respx.mock:
        respx.get(URL).respond(json={"results": [_task("1")]})
        await run_source(source, repo, FixedClock(T1))

        respx.get(URL).respond(status_code=500)
        await run_source(source, repo, FixedClock(T2))

    assert _ids(repo) == ["1"]
    status = repo.get_status("todoist")
    assert status is not None
    assert status.last_success == T1
    assert status.last_error is not None
    assert "500" in status.last_error
