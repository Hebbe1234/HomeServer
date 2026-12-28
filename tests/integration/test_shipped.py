from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.dev_activity import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.shipped_job import load_history, load_shipped, run_shipped, week_key
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

SUNDAY = datetime(2026, 12, 6, 7, 0, tzinfo=UTC)  # 08:00 in Copenhagen
WEEK = "2026-W49"


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(SUNDAY))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


def pr_record(number: int, title: str, days_ago: float = 1.0, **extra: object) -> Record:
    at = SUNDAY - timedelta(days=days_ago)
    payload = {
        "number": number,
        "title": title,
        "merged_at": at.isoformat(),
        "author": "agent",
        "labels": [],
        **extra,
    }
    return Record("github", "merged_pr", str(number), payload, at)


def seed(session: Session, *records: Record) -> None:
    repo = Repository(session)
    for r in records:
        repo.upsert_record(r)
    session.flush()


async def get(app: FastAPI, path: str = "/shipped") -> httpx.Response:
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1))
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
        return await c.get(path)


def test_week_key_is_iso_week() -> None:
    assert week_key(SUNDAY.date()) == WEEK
    assert week_key(datetime(2027, 1, 3, tzinfo=UTC).date()) == "2026-W53"


def test_run_stores_one_record_per_iso_week_and_is_idempotent(session: Session) -> None:
    seed(session, pr_record(1, "Edition: daily build"), pr_record(2, "Edition: card"))
    repo = Repository(session)
    run_shipped(repo, FixedClock(SUNDAY), "UTC")
    run_shipped(repo, FixedClock(SUNDAY + timedelta(hours=1)), "UTC")  # same ISO week
    records = repo.list_records("shipped", "shipped_week")
    assert [r.external_id for r in records] == [WEEK]
    shipped = load_shipped(repo, None)
    assert shipped.week == WEEK
    assert [i.sentence for i in shipped.items] == ["Edition: card (+1 more)"]
    assert shipped.items[0].link == "#/edition"


def test_run_only_acts_on_sundays(session: Session) -> None:
    seed(session, pr_record(1, "Edition: daily build"))
    repo = Repository(session)
    assert run_shipped(repo, FixedClock(SUNDAY - timedelta(days=1)), "UTC") is False
    assert repo.list_records("shipped", "shipped_week") == []


def test_empty_week_stores_empty_list(session: Session) -> None:
    repo = Repository(session)
    run_shipped(repo, FixedClock(SUNDAY), "UTC")
    shipped = load_shipped(repo, WEEK)
    assert (shipped.week, shipped.items) == (WEEK, [])


def test_pr_titles_of_skipped_prs_never_reach_the_record(session: Session) -> None:
    seed(session, pr_record(3, "chore: secret tidy"), pr_record(4, "Day: shows bin day"))
    repo = Repository(session)
    run_shipped(repo, FixedClock(SUNDAY), "UTC")
    [record] = repo.list_records("shipped", "shipped_week")
    assert "secret tidy" not in str(record.payload)


async def test_endpoint_is_200_and_empty_before_first_run(app: FastAPI) -> None:
    response = await get(app)
    assert response.status_code == 200
    assert response.json() == {"week": None, "items": [], "generated_at": None, "dismissed": False}


async def test_endpoint_latest_and_by_week(app: FastAPI, session: Session) -> None:
    seed(session, pr_record(1, "Day: shows bin day"))
    run_shipped(Repository(session), FixedClock(SUNDAY), "UTC")
    body = (await get(app)).json()
    assert body["week"] == WEEK
    assert body["items"] == [
        {"area": "Day", "sentence": "Day: shows bin day", "link": "#/", "plain": None}
    ]
    assert (await get(app, f"/shipped?week={WEEK}")).json() == body
    other = (await get(app, "/shipped?week=2026-W01")).json()
    assert other == {"week": "2026-W01", "items": [], "generated_at": None, "dismissed": False}
    assert (await get(app, "/shipped?week=nope")).status_code == 422


async def post(app: FastAPI, path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1))
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
        return await c.post(path)


async def test_dismiss_hides_the_week_until_the_next_log(app: FastAPI, session: Session) -> None:
    seed(session, pr_record(1, "Day: shows bin day"))
    run_shipped(Repository(session), FixedClock(SUNDAY), "UTC")
    assert (await get(app)).json()["dismissed"] is False
    assert (await post(app, "/shipped/dismiss")).status_code == 204
    assert (await post(app, "/shipped/dismiss")).status_code == 204  # idempotent
    assert (await get(app)).json()["dismissed"] is True
    next_sunday = SUNDAY + timedelta(days=7)
    run_shipped(Repository(session), FixedClock(next_sunday), "UTC")
    body = (await get(app)).json()
    assert (body["week"], body["dismissed"]) == ("2026-W50", False)
    assert (await get(app, f"/shipped?week={WEEK}")).json()["dismissed"] is True


async def test_dismiss_without_a_log_is_404(app: FastAPI) -> None:
    assert (await post(app, "/shipped/dismiss")).status_code == 404


@asynccontextmanager
async def connect(app: FastAPI) -> AsyncIterator[ClientSession]:
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")
    async with (
        http,
        app.state.mcp.session_manager.run(),
        streamable_http_client("http://localhost/mcp", http_client=http) as (read, write),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        yield client


async def test_mcp_matches_rest(app: FastAPI, session: Session) -> None:
    seed(session, pr_record(1, "Day: shows bin day"))
    run_shipped(Repository(session), FixedClock(SUNDAY), "UTC")
    rest = (await get(app)).json()
    async with connect(app) as client:
        result = await client.call_tool("get_shipped", {})
    assert result.structured_content == rest


def test_history_rebuilds_weeks_that_have_no_stored_log(session: Session) -> None:
    seed(
        session,
        pr_record(1, "Day: shows bin day", days_ago=15),  # 2026-W47
        pr_record(2, "Fuel: cheaper", days_ago=1),  # 2026-W49, stored below
    )
    repo = Repository(session)
    run_shipped(repo, FixedClock(SUNDAY), "UTC")
    weeks = load_history(repo, SUNDAY + timedelta(days=1), "Europe/Copenhagen")
    assert [(w.week, [i.sentence for i in w.items]) for w in weeks] == [
        ("2026-W49", ["Fuel: cheaper"]),
        ("2026-W48", []),
        ("2026-W47", ["Day: shows bin day"]),
    ]


def test_history_leaves_out_the_week_that_is_not_over(session: Session) -> None:
    seed(session, pr_record(1, "Day: shows bin day"))
    before_the_log = SUNDAY - timedelta(hours=1)  # Sunday 07:00 local
    assert load_history(Repository(session), before_the_log, "Europe/Copenhagen") == []


async def test_history_endpoint_lists_weeks_newest_first(app: FastAPI, session: Session) -> None:
    seed(session, pr_record(1, "Day: shows bin day", days_ago=8))
    seed(session, pr_record(2, "Fuel: cheaper", days_ago=1))
    body = (await get(app, "/shipped/history")).json()
    assert [w["week"] for w in body["weeks"]] == ["2026-W49", "2026-W48"]
    assert body["weeks"][1]["items"] == [
        {"area": "Day", "sentence": "Day: shows bin day", "link": "#/", "plain": None}
    ]


async def test_plain_text_is_stored_and_served_with_its_sentence(
    app: FastAPI, session: Session
) -> None:
    seed(session, pr_record(1, "Day: shows bin day"))
    run_shipped(Repository(session), FixedClock(SUNDAY), "UTC")
    plain = "The first screen now says when the bins are emptied."
    body = {"week": WEEK, "items": [{"sentence": "Day: shows bin day", "plain": plain}]}
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1))
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
        assert (await c.post("/shipped/plain", json=body)).status_code == 204
    assert (await get(app)).json()["items"][0]["plain"] == plain
    history = (await get(app, "/shipped/history")).json()
    assert history["weeks"][0]["items"][0]["plain"] == plain
