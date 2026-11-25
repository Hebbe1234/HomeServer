from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.source_pages import BadgeRegistry
from homeserver.sources.base import Record, SourceRegistry
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

T0 = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)


class FakeSource:
    def __init__(self, name: str) -> None:
        self.name = name
        self.interval_minutes = 60
        self.max_age_minutes = 30

    async def fetch(self) -> list[Record]:
        return []


def boom(repo: Repository, settings: Settings, clock: Clock) -> int | None:
    raise RuntimeError("nope")


def boom_attention(repo: Repository, settings: Settings, clock: Clock) -> bool:
    raise RuntimeError("nope")


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(T0)


@pytest.fixture
def app(database_url: str, session: Session, clock: FixedClock) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    sources = SourceRegistry()
    for name in ("counted", "plain", "stale", "failing", "zero", "raises", "alert", "alertboom"):
        sources.register(FakeSource(name))
    app = create_app(settings, registry=sources, clock=clock)
    badges = BadgeRegistry()
    badges.register_badge("counted", "Counted", lambda repo, s, c: 4)
    badges.register_badge("plain", "Plain")
    badges.register_badge("stale", "Stale", lambda repo, s, c: 1)
    badges.register_badge("failing", "Failing")
    badges.register_badge("disabled", "Disabled", lambda repo, s, c: 9)
    badges.register_badge("zero", "Zero", lambda repo, s, c: 0)
    badges.register_badge("raises", "Raises", boom)
    badges.register_badge("alert", "Alert", attention_fn=lambda repo, s, c: True)
    badges.register_badge("alertboom", "Alert boom", attention_fn=boom_attention)
    badges.register_badge("local", "Local", lambda repo, s, c: 2, sourceless=True)
    app.state.badges = badges
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    repo = Repository(session)
    repo.mark_success("counted", T0)
    repo.mark_success("plain", T0)
    repo.mark_success("zero", T0)
    repo.mark_success("raises", T0)
    repo.mark_success("alert", T0)
    repo.mark_success("alertboom", T0)
    repo.mark_success("stale", T0 - timedelta(hours=2))
    repo.mark_success("failing", T0)
    repo.mark_error("failing", T0, "HTTP 503")
    yield app
    app.state.engine.dispose()


async def get_badges(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/sources/badges")


async def test_badges_map_all_states_in_registration_order(app: FastAPI) -> None:
    response = await get_badges(app)

    assert response.status_code == 200
    by_id = {b["id"]: b for b in response.json()}
    assert list(by_id) == [
        "counted",
        "plain",
        "stale",
        "failing",
        "disabled",
        "zero",
        "raises",
        "alert",
        "alertboom",
        "local",
    ]
    assert by_id["counted"] == {
        "id": "counted",
        "label": "Counted",
        "count": 4,
        "stale": False,
        "error": None,
        "enabled": True,
        "attention": False,
    }
    assert by_id["plain"]["count"] is None
    assert by_id["stale"]["stale"] is True
    assert by_id["stale"]["count"] == 1
    assert by_id["failing"]["error"] == "HTTP 503"
    assert by_id["disabled"] == {
        "id": "disabled",
        "label": "Disabled",
        "count": None,
        "stale": False,
        "error": None,
        "enabled": False,
        "attention": False,
    }
    assert by_id["zero"]["count"] is None
    assert by_id["raises"]["count"] is None
    assert by_id["raises"]["enabled"] is True


async def test_disallowed_host_still_rejected(app: FastAPI) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://evil.example") as client:
        response = await client.get("/sources/badges")

    assert response.status_code == 400


async def test_sourceless_badge_is_enabled_without_a_source(app: FastAPI) -> None:
    response = await get_badges(app)

    by_id = {b["id"]: b for b in response.json()}
    assert by_id["local"] == {
        "id": "local",
        "label": "Local",
        "count": 2,
        "stale": False,
        "error": None,
        "enabled": True,
        "attention": False,
    }


async def test_attention_is_reported_and_a_failing_check_is_false(app: FastAPI) -> None:
    by_id = {b["id"]: b for b in (await get_badges(app)).json()}
    assert by_id["alert"]["attention"] is True
    assert by_id["alertboom"]["attention"] is False
    assert by_id["counted"]["attention"] is False
