from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy import Engine, inspect, select
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.pruning_admin import make_pruning_job, muted, take_snapshot
from homeserver.store.models import PruningSnapshotRow, SourceRunRow, TasteDecisionRow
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
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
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
    assert names <= set(inspect(engine).get_table_names())
    try:
        command.downgrade(config, "0039")
        assert not names & set(inspect(engine).get_table_names())
    finally:
        command.upgrade(config, "head")
    assert names <= set(inspect(engine).get_table_names())
