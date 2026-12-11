from datetime import UTC, datetime

import httpx
import respx
from sqlalchemy.orm import Session

from homeserver.sources.arr.client import ArrService
from homeserver.sources.arr.source import ArrSource
from homeserver.sources.base import run_source
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.unit.test_arr_source import RADARR, SONARR, _mock

NOW = datetime(2026, 12, 4, 8, 0, tzinfo=UTC)


async def test_run_stores_records_and_status(session: Session) -> None:
    repo = Repository(session)
    with respx.mock(assert_all_called=False) as router:
        _mock(router, SONARR)
        _mock(router, RADARR)
        source = ArrSource([SONARR, RADARR], 30, 120, now=lambda: NOW)
        assert await run_source(source, repo, FixedClock(NOW)) is True
    assert len(repo.list_records("arr", "calendar")) == 5
    assert len(repo.list_records("arr", "health")) == 2
    assert len(repo.list_records("arr", "inventory")) == 4
    status = repo.get_status("arr")
    assert status is not None and status.last_error is None


async def test_run_degraded_service_keeps_success_and_shows_error(session: Session) -> None:
    repo = Repository(session)
    svc = ArrService("sonarr", SONARR.url, "secretkey")
    with respx.mock() as router:
        router.route(host="sonarr.test").mock(side_effect=httpx.ConnectError("boom"))
        source = ArrSource([svc], 30, 120, now=lambda: NOW)
        assert await run_source(source, repo, FixedClock(NOW)) is True
    status = repo.get_status("arr")
    assert status is not None and status.last_error is not None
    assert "sonarr" in status.last_error and "secretkey" not in status.last_error


async def test_run_unconfigured_status(session: Session) -> None:
    repo = Repository(session)
    assert await run_source(ArrSource([], 30, 120), repo, FixedClock(NOW)) is True
    status = repo.get_status("arr")
    assert status is not None and status.last_error == "unconfigured"
