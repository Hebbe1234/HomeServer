import json
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
GB = 1_000_000_000


def _app(database_url: str, session: Session) -> FastAPI:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


def _seed(session: Session, swap_pct: float, cache_gb: float) -> None:
    repo = Repository(session)
    for h in range(8):
        at = NOW - timedelta(hours=h)
        repo.upsert_record(
            Record(
                "squeeze",
                "pressure",
                at.isoformat(),
                {
                    "swap_total_bytes": 4 * GB,
                    "swap_used_bytes": int(4 * GB * swap_pct / 100),
                    "memory_some_avg10": 1.5,
                    "claude_processes": 2,
                    "claude_rss_bytes": 1,
                    "secret_extra": "must not leak",
                },
                at,
            )
        )
    at = NOW - timedelta(hours=8)
    repo.upsert_record(
        Record(
            "squeeze",
            "docker_ledger",
            at.date().isoformat(),
            {
                "build_cache_bytes": int(cache_gb * GB),
                "build_cache_reclaimable_bytes": int(cache_gb * GB),
                "containers": [{"name": "jellyfin", "mem_bytes": 5, "mem_limit_bytes": 10}],
            },
            at,
        )
    )
    session.flush()


async def _get(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/squeeze")


async def test_empty_box(database_url: str, session: Session) -> None:
    app = _app(database_url, session)
    body = (await _get(app)).json()
    app.state.engine.dispose()

    assert body["verdict"] is None and body["pressure"] is None and body["ledger"] is None
    assert len(body["trend"]) == 7


async def test_healthy_box_has_numbers_and_no_verdict(database_url: str, session: Session) -> None:
    _seed(session, swap_pct=30, cache_gb=2)
    app = _app(database_url, session)
    body = (await _get(app)).json()
    app.state.engine.dispose()

    assert body["verdict"] is None
    assert body["pressure"]["memory_some_avg10"] == 1.5
    assert body["ledger"]["build_cache_bytes"] == 2 * GB
    assert body["trend"][-1]["swap_pct_max"] == 30.0
    assert body["trend"][-1]["build_cache_bytes"] == 2 * GB


async def test_swap_squeeze_verdict_and_no_stray_fields(
    database_url: str, session: Session
) -> None:
    _seed(session, swap_pct=90, cache_gb=2)
    app = _app(database_url, session)
    response = await _get(app)
    app.state.engine.dispose()

    body = response.json()
    assert body["verdict"]["kind"] == "swap"
    assert body["verdict"]["fix"] == "trim jellyfin limit"
    assert "secret_extra" not in json.dumps(body)


async def test_cache_over_cap_verdict(database_url: str, session: Session) -> None:
    _seed(session, swap_pct=30, cache_gb=63.5)
    app = _app(database_url, session)
    body = (await _get(app)).json()
    app.state.engine.dispose()

    assert body["verdict"]["kind"] == "build_cache"
    assert body["verdict"]["fix"] == "prune build cache"
