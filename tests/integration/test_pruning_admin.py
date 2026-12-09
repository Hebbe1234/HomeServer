from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
import respx
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import Engine, inspect, select
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.pruning_admin import make_pruning_job, muted, take_snapshot
from homeserver.store.models import (
    PruningAnswerRow,
    PruningSnapshotRow,
    SourceRunRow,
    TasteDecisionRow,
)
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.conftest import REPO_ROOT

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def seed(session: Session) -> None:
    for i in range(60):
        session.add(
            SourceRunRow(
                source="scrapey",
                started_at=NOW - timedelta(days=80) + timedelta(hours=i * 20),
                ok=i >= 45,
                records=0,
            )
        )
    session.flush()


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    settings = Settings(
        database_url=database_url,
        home_lat=55.68,
        home_lon=12.57,
        github_admin_token=SecretStr("t"),
    )
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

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


async def test_answer_persists_and_reanswer_replaces(app: FastAPI, session: Session) -> None:
    seed(session)
    first = (await call(app, "GET", "/admin/pruning")).json()
    row = first["rows"][0]
    assert (row["name"], row["verdict"], row["answer"]) == ("scrapey", "retire", None)

    resp = await call(app, "POST", "/admin/pruning/source:scrapey", json={"verdict": "mute"})
    assert resp.status_code == 204
    row = (await call(app, "GET", "/admin/pruning")).json()["rows"][0]
    assert row["answer"] == "mute" and row["answered_at"].startswith("2026-12-09")
    assert muted(Repository(session)) == {("source", "scrapey")}

    # Mute is reversed from the same section by answering keep.
    await call(app, "POST", "/admin/pruning/source:scrapey", json={"verdict": "keep"})
    assert (await call(app, "GET", "/admin/pruning")).json()["rows"][0]["answer"] == "keep"
    assert muted(Repository(session)) == set()


async def test_answer_is_written_to_the_taste_ledger(app: FastAPI, session: Session) -> None:
    seed(session)
    await call(app, "POST", "/admin/pruning/source:scrapey", json={"verdict": "retire"})
    await call(app, "POST", "/admin/pruning/source:scrapey", json={"verdict": "keep"})
    rows = session.scalars(select(TasteDecisionRow).where(TasteDecisionRow.issue_number < 0)).all()
    assert [(r.outcome, r.title) for r in rows] == [
        ("approved", "Pruning review: keep source scrapey")
    ]


async def test_validation(app: FastAPI, session: Session) -> None:
    seed(session)
    assert (
        await call(app, "POST", "/admin/pruning/source:scrapey", json={"verdict": "nuke"})
    ).status_code == 422
    assert (await call(app, "POST", "/admin/pruning/source:scrapey", json={})).status_code == 422
    assert (
        await call(app, "POST", "/admin/pruning/bogus", json={"verdict": "keep"})
    ).status_code == 404
    assert (
        await call(app, "POST", "/admin/pruning/source:nothing", json={"verdict": "keep"})
    ).status_code == 404


def test_snapshot_taken_once_per_interval_and_due_until_answered(session: Session) -> None:
    seed(session)
    repo = Repository(session)
    assert take_snapshot(repo, NOW, 90) is True
    assert take_snapshot(repo, NOW + timedelta(days=89), 90) is False
    assert take_snapshot(repo, NOW + timedelta(days=90), 90) is True
    assert len(session.scalars(select(PruningSnapshotRow)).all()) == 2


async def test_due_flag(app: FastAPI, session: Session) -> None:
    seed(session)
    assert (await call(app, "GET", "/admin/pruning")).json()["snapshot"] == {
        "taken_at": None,
        "due": False,
    }
    take_snapshot(Repository(session), NOW - timedelta(days=1), 90)
    session.flush()
    snap = (await call(app, "GET", "/admin/pruning")).json()["snapshot"]
    assert snap["due"] is True and snap["taken_at"].startswith("2026-12-08")
    await call(app, "POST", "/admin/pruning/source:scrapey", json={"verdict": "retire"})
    assert (await call(app, "GET", "/admin/pruning")).json()["snapshot"]["due"] is False


async def test_quarterly_job_with_fixed_clock(session: Session) -> None:
    seed(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    clock = FixedClock(NOW)
    job = make_pruning_job(open_repo, clock, 90)
    await job()
    await job()  # same day: no second snapshot
    snaps = session.scalars(select(PruningSnapshotRow)).all()
    assert len(snaps) == 1 and snaps[0].taken_at == NOW
    assert snaps[0].review["as_of"] == date(2026, 12, 9).isoformat()
    clock.advance(timedelta(days=91))
    await job()
    assert len(session.scalars(select(PruningSnapshotRow)).all()) == 2


def test_migration_creates_and_drops_tables(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    names = {"pruning_answer", "pruning_snapshot"}
    cols = {c["name"] for c in inspect(engine).get_columns("pruning_answer")}
    assert "issue_number" in cols
    assert names <= set(inspect(engine).get_table_names())
    try:
        command.downgrade(config, "0040")
        cols = {c["name"] for c in inspect(engine).get_columns("pruning_answer")}
        assert "issue_number" not in cols
    finally:
        command.upgrade(config, "head")
    assert names <= set(inspect(engine).get_table_names())


ISSUES = "https://api.github.com/repos/Hebbe1234/HomeServer/issues"


def _created() -> httpx.Response:
    return httpx.Response(
        201,
        json={"number": 1300, "title": "t", "html_url": "https://x/1300", "labels": []},
    )


@respx.mock
async def test_retire_files_one_pruning_issue_and_is_idempotent(
    app: FastAPI, session: Session
) -> None:
    seed(session)
    route = respx.post(ISSUES).mock(side_effect=lambda r: _created())
    respx.post("https://api.github.com/graphql").mock(
        return_value=httpx.Response(200, json={"errors": [{"message": "x"}]})
    )
    for _ in range(2):
        resp = await call(app, "POST", "/admin/pruning/source:scrapey", json={"verdict": "retire"})
        assert resp.status_code == 204
    assert route.call_count == 1
    import json as _json

    sent = _json.loads(route.calls[0].request.content)
    assert sent["labels"] == ["pruning"]
    assert "auto-breakdown" not in sent["labels"]
    assert "scrapey" in sent["title"]
    assert "45 of 60 runs failed" in sent["body"]
    assert session.get(PruningAnswerRow, ("source", "scrapey")).issue_number == 1300  # type: ignore[union-attr]
    row = (await call(app, "GET", "/admin/pruning")).json()["rows"][0]
    assert row["issue_number"] == 1300


@respx.mock
async def test_mute_and_keep_file_no_issue(app: FastAPI, session: Session) -> None:
    seed(session)
    route = respx.post(ISSUES).mock(side_effect=lambda r: _created())
    for verdict in ("mute", "keep"):
        await call(app, "POST", "/admin/pruning/source:scrapey", json={"verdict": verdict})
    assert route.call_count == 0


@respx.mock
async def test_retire_survives_github_failure_and_retries(app: FastAPI, session: Session) -> None:
    seed(session)
    route = respx.post(ISSUES).mock(return_value=httpx.Response(500))
    respx.post("https://api.github.com/graphql").mock(
        return_value=httpx.Response(200, json={"errors": [{"message": "x"}]})
    )
    resp = await call(app, "POST", "/admin/pruning/source:scrapey", json={"verdict": "retire"})
    assert resp.status_code == 204
    assert session.get(PruningAnswerRow, ("source", "scrapey")).issue_number is None  # type: ignore[union-attr]
    route.mock(side_effect=lambda r: _created())
    await call(app, "POST", "/admin/pruning/source:scrapey", json={"verdict": "retire"})
    assert session.get(PruningAnswerRow, ("source", "scrapey")).issue_number == 1300  # type: ignore[union-attr]


async def test_today_marks_muted_sources(app: FastAPI, session: Session) -> None:
    seed(session)
    for name in ("scrapey", "gcal"):
        session.add(PruningAnswerRow(kind="source", name=name, verdict="mute", answered_at=NOW))
    session.flush()
    body = (await call(app, "GET", "/today")).json()
    assert body["sources"]["gcal"]["muted"] is True
    assert body["sources"]["todoist"]["muted"] is False


async def test_weekly_review_skips_muted_sources(app: FastAPI, session: Session) -> None:
    before = (await call(app, "GET", "/weekly-review")).json()
    assert "garmin" in before["sources_missing"]
    session.add(PruningAnswerRow(kind="source", name="garmin", verdict="mute", answered_at=NOW))
    session.flush()
    after = (await call(app, "GET", "/weekly-review")).json()
    assert "garmin" not in after["sources_missing"]
    assert "weather" in after["sources_missing"]
