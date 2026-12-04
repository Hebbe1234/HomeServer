from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.api.pencilled import make_weekly_job
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.unit.ics_parse import parse

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)  # Tuesday


def tasks(*items: dict[str, object]) -> Record:
    return Record("todoist", "task_snapshot", "x", {"tasks": list(items)}, NOW)


def task(tid: str, **extra: object) -> dict[str, object]:
    return {
        "id": tid,
        "content": f"Task {tid}",
        "due": None,
        "priority": 1,
        "project_id": "p",
        **extra,
    }


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


async def get(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get(url)


def seed(session: Session) -> None:
    Repository(session).upsert_record(
        tasks(
            task("a", duration_minutes=30),
            task("nodur"),
            task("hidden", duration_minutes=30, labels=["gemt"]),
        )
    )
    session.commit()


async def test_pencilled_lists_blocks_for_tasks_with_a_duration(
    app: FastAPI, session: Session
) -> None:
    seed(session)
    body = (await get(app, "/pencilled")).json()
    assert [b["task_id"] for b in body] == ["a"]
    assert body[0]["title"] == "Task a"
    start = datetime.fromisoformat(body[0]["start"])
    assert start >= NOW and (datetime.fromisoformat(body[0]["end"]) - start).seconds == 1800


async def test_pencilled_is_empty_without_tasks(app: FastAPI) -> None:
    assert (await get(app, "/pencilled")).json() == []


async def test_feed_carries_the_same_blocks_with_stable_uids(
    app: FastAPI, session: Session
) -> None:
    seed(session)
    blocks = (await get(app, "/pencilled")).json()
    _, events = parse((await get(app, "/feed/calendar.ics")).text)
    pencils = [e for e in events if e["UID"].startswith("pencil-")]
    assert [e["UID"] for e in pencils] == ["pencil-a@homeserver"]
    assert pencils[0]["STATUS"] == "TENTATIVE"
    stamp = datetime.fromisoformat(blocks[0]["start"]).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    assert pencils[0]["DTSTART"] == stamp


async def test_today_carries_the_blocks_that_start_on_that_day(
    app: FastAPI, session: Session
) -> None:
    seed(session)
    blocks = (await get(app, "/pencilled")).json()
    day = datetime.fromisoformat(blocks[0]["start"]).astimezone(ZoneInfo("Europe/Copenhagen"))
    body = (await get(app, f"/today?date={day.date().isoformat()}")).json()
    assert [b["task_id"] for b in body["pencilled"]] == ["a"]
    assert body["pencilled"][0]["title"] == "Task a"
    other = (await get(app, f"/today?date={(day.date() + timedelta(days=30)).isoformat()}")).json()
    assert other["pencilled"] == []


async def test_today_has_no_pencilled_without_tasks(app: FastAPI) -> None:
    assert (await get(app, "/today")).json()["pencilled"] == []


async def test_weekly_job_stores_block_count_and_minutes(
    app: FastAPI, session: Session, database_url: str
) -> None:
    seed(session)
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    await make_weekly_job(settings, open_repo, FixedClock(NOW))()
    rec = Repository(session).latest_record("pencilled", "weekly")
    assert rec is not None
    assert rec.payload == {"blocks": 1, "minutes": 30}
