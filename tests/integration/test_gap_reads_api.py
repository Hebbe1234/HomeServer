from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

TZ = ZoneInfo("Europe/Copenhagen")
NOW = datetime(2026, 12, 7, 8, 0, tzinfo=TZ)  # Monday 08:00


@pytest.fixture
def archive_dir(tmp_path: Path) -> Path:
    return tmp_path / "archive"


@pytest.fixture
def app(database_url: str, archive_dir: Path, session: Session) -> Iterator[FastAPI]:
    settings = Settings(
        database_url=database_url, home_lat=55.68, home_lon=12.57, archive_dir=str(archive_dir)
    )
    app = create_app(settings, clock=FixedClock(NOW.astimezone(UTC)))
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


def article(
    session: Session,
    archive_dir: Path,
    bid: int,
    words: int,
    days_ago: int = 5,
    archived: bool = False,
    copy: bool = True,
) -> None:
    saved = NOW - timedelta(days=days_ago)
    Repository(session).upsert_record(
        Record(
            "instapaper",
            "bookmark",
            str(bid),
            {
                "id": bid,
                "url": f"https://www.example.com/{bid}",
                "title": f"Article {bid}",
                "saved_at": saved.isoformat(),
                "archived": archived,
                "folder": "archive" if archived else "unread",
                "gone": False,
            },
            NOW,
        )
    )
    if copy:
        archive_dir.mkdir(parents=True, exist_ok=True)
        (archive_dir / f"{bid}.txt").write_text("word " * words)
        Repository(session).upsert_archive_item(
            bid,
            f"https://www.example.com/{bid}",
            "saved",
            str(archive_dir / f"{bid}.html"),
            10,
            NOW,
            None,
        )


def calendar(session: Session) -> None:
    def ev(i: str, h1: int, m1: int, h2: int, m2: int) -> dict[str, object]:
        day = "2026-12-07"
        return {
            "id": i,
            "summary": i,
            "start": f"{day}T{h1:02d}:{m1:02d}:00+01:00",
            "end": f"{day}T{h2:02d}:{m2:02d}:00+01:00",
            "all_day": False,
        }

    # 09:00-10:00, then 10:40 start -> gap 10:10-10:30 (20 min); 11:30-11:50 busy, 11:50 buffer...
    events = [ev("a", 9, 0, 10, 0), ev("b", 10, 40, 11, 30), ev("c", 12, 0, 17, 0)]
    Repository(session).upsert_record(
        Record("gcal", "event_snapshot", "x", {"events": events}, NOW)
    )


async def test_offers_the_longest_fitting_article_for_a_short_gap(
    app: FastAPI, session: Session, archive_dir: Path
) -> None:
    calendar(session)
    article(session, archive_dir, 1, 800)  # 4 min
    article(session, archive_dir, 2, 3000)  # 15 min
    article(session, archive_dir, 3, 6000)  # 30 min, too long for any short gap
    article(session, archive_dir, 4, 3000, archived=True)  # already read
    article(session, archive_dir, 5, 3000, copy=False)  # no copy, no reading time
    session.commit()

    body = (await get(app, "/gap-reads")).json()

    assert [(r["id"], r["minutes"]) for r in body][:1] == [("2", 15)]
    assert body[0]["title"] == "Article 2"
    assert body[0]["offline_url"] == "/instapaper/2/offline"
    assert datetime.fromisoformat(body[0]["start"]) == datetime(2026, 12, 7, 10, 10, tzinfo=TZ)
    assert datetime.fromisoformat(body[0]["end"]) == datetime(2026, 12, 7, 10, 30, tzinfo=TZ)
    assert len({r["id"] for r in body}) == len(body)
    assert "3" not in {r["id"] for r in body} and "4" not in {r["id"] for r in body}


async def test_empty_without_reading_times(app: FastAPI, session: Session) -> None:
    calendar(session)
    session.commit()
    assert (await get(app, "/gap-reads")).json() == []


async def test_empty_when_no_gap_qualifies(
    app: FastAPI, session: Session, archive_dir: Path
) -> None:
    article(session, archive_dir, 1, 800)
    session.commit()
    # No calendar: the gaps are whole working blocks (more than 25 minutes).
    assert (await get(app, "/gap-reads")).json() == []


async def test_mcp_tool_matches_the_rest_endpoint(
    app: FastAPI, session: Session, archive_dir: Path
) -> None:
    calendar(session)
    article(session, archive_dir, 2, 3000)
    session.commit()
    rest = (await get(app, "/gap-reads")).json()
    async with connect(app) as client:
        result = await client.call_tool("get_gap_reads", {})
        listed = await client.list_tools()

    assert result.is_error is False
    assert result.structured_content is not None
    assert result.structured_content["reads"] == rest
    assert rest
    assert "get_gap_reads" in {t.name for t in listed.tools}


async def post(app: FastAPI, url: str, body: dict[str, object]) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.post(url, json=body)


async def test_skip_and_read_hide_the_article(
    app: FastAPI, session: Session, archive_dir: Path
) -> None:
    calendar(session)
    article(session, archive_dir, 2, 3000)
    session.commit()
    assert [r["id"] for r in (await get(app, "/gap-reads")).json()][:1] == ["2"]

    for _ in range(2):  # repeated posts are fine
        assert (
            await post(app, "/gap-reads/feedback", {"id": "2", "action": "skip"})
        ).status_code == 204
    assert all(r["id"] != "2" for r in (await get(app, "/gap-reads")).json())

    await post(app, "/gap-reads/feedback", {"id": "2", "action": "read"})
    assert all(r["id"] != "2" for r in (await get(app, "/gap-reads")).json())


async def test_feedback_rejects_unknown_action(app: FastAPI) -> None:
    r = await post(app, "/gap-reads/feedback", {"id": "2", "action": "love"})
    assert r.status_code == 422
