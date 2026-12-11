from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.almanac import Entry
from homeserver.api.almanac import get_entries
from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.test_cooling_off import connect

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def entry(ident: str, month: int, day: int) -> Entry:
    return Entry(
        ident,
        ident.title(),
        "https://x.dk",
        date(2026, 12, 1),
        {"month": month, "day": day},
        {},
        False,
    )


ENTRIES = [entry("year-end", 12, 31), entry("spring", 3, 15)]


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    app = create_app(
        Settings(database_url=database_url, home_lat=55.68, home_lon=12.57), clock=FixedClock(NOW)
    )
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    app.dependency_overrides[get_entries] = lambda: ENTRIES

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


async def call(app: FastAPI, method: str, url: str, **kw: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.request(method, url, **kw)  # type: ignore[arg-type]


async def test_lists_due_entries_within_days(app: FastAPI) -> None:
    body = (await call(app, "GET", "/almanac")).json()
    assert [(i["id"], i["date"], i["days_until"]) for i in body["items"]] == [
        ("year-end", "2026-12-31", 20)
    ]
    wide = (await call(app, "GET", "/almanac?days=200")).json()
    assert [i["id"] for i in wide["items"]] == ["year-end", "spring"]


async def test_days_out_of_range_is_422(app: FastAPI) -> None:
    assert (await call(app, "GET", "/almanac?days=0")).status_code == 422


async def test_dismiss_hides_this_year_and_returns_next_year(app: FastAPI) -> None:
    res = await call(app, "POST", "/almanac/year-end/dismiss")
    assert res.status_code == 200 and res.json()["year"] == 2026
    assert (await call(app, "GET", "/almanac")).json()["items"] == []
    nxt = (await call(app, "GET", "/almanac?days=400")).json()["items"]
    assert [(i["id"], i["date"]) for i in nxt] == [
        ("spring", "2027-03-15"),
        ("year-end", "2027-12-31"),
    ]


async def test_snooze_hides_until_the_date(app: FastAPI, session: Session) -> None:
    res = await call(app, "POST", "/almanac/year-end/snooze", json={"until": "2026-12-20"})
    assert res.status_code == 200 and res.json()["snoozed_until"] == "2026-12-20"
    assert (await call(app, "GET", "/almanac")).json()["items"] == []
    app.state.clock = FixedClock(datetime(2026, 12, 20, 8, 0, tzinfo=UTC))
    assert [i["id"] for i in (await call(app, "GET", "/almanac")).json()["items"]] == ["year-end"]


async def test_snooze_must_be_in_the_future_and_key_known(app: FastAPI) -> None:
    past = await call(app, "POST", "/almanac/year-end/snooze", json={"until": "2026-12-11"})
    assert past.status_code == 422
    assert (await call(app, "POST", "/almanac/nope/dismiss")).status_code == 404
    assert (
        await call(app, "POST", "/almanac/nope/snooze", json={"until": "2027-01-01"})
    ).status_code == 404


async def test_repo_upsert_replaces_earlier_answer(session: Session) -> None:
    repo = Repository(session)
    repo.set_almanac_dismissal("k", 2026, dismissed=True, snoozed_until=None)
    repo.set_almanac_dismissal("k", 2026, dismissed=False, snoozed_until=date(2026, 12, 20))
    [row] = repo.list_almanac_dismissals()
    assert (row.entry_key, row.year, row.dismissed, row.snoozed_until) == (
        "k",
        2026,
        False,
        date(2026, 12, 20),
    )


async def test_mcp_get_almanac_hides_dismissed(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("homeserver.mcp.server.load_almanac", lambda: ENTRIES)
    await call(app, "POST", "/almanac/year-end/dismiss")
    async with connect(app) as client:
        res = await client.call_tool("get_almanac", {"days": 400})
        bad = await client.call_tool("get_almanac", {"days": 0})
    assert res.structured_content is not None
    assert [i["date"] for i in res.structured_content["items"]] == ["2027-03-15", "2027-12-31"]
    assert bad.is_error is True
