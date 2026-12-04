from datetime import UTC, date, datetime, timedelta

import httpx
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.errata import card_hit_rates, errata_line, get_errata, record_claim
from homeserver.main import create_app
from homeserver.store.models import ClaimRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 8, 8, 0, tzinfo=UTC)  # Tuesday
TODAY = date(2026, 12, 8)
MADE = datetime(2026, 12, 1, 7, 0, tzinfo=UTC)


def _claim(
    session: Session, kind: str, day: date, outcome: str, detail: str = "", key: str = "k"
) -> None:
    record_claim(session, kind, day, {}, key, MADE)
    row = session.query(ClaimRow).filter_by(kind=kind, subject_date=day, grader_key=key).one()
    row.outcome, row.detail, row.graded_at = outcome, detail, NOW


def _app(database_url: str, session: Session) -> FastAPI:
    settings = Settings(database_url=database_url, home_lat=55.7, home_lon=12.5)
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    return app


def test_hit_rate_over_28_days_leaves_out_ungradable_and_old(session: Session) -> None:
    for i in range(3):
        _claim(session, "sky_tonight", TODAY - timedelta(days=i + 1), "hit")
    _claim(session, "sky_tonight", TODAY - timedelta(days=4), "miss", "claimed 10 % cloud")
    _claim(session, "sky_tonight", TODAY - timedelta(days=5), "ungradable")
    _claim(session, "sky_tonight", TODAY - timedelta(days=40), "miss")
    (sky,) = get_errata(Repository(session), TODAY).kinds
    assert (sky.kind, sky.hits, sky.misses, sky.graded, sky.hit_rate) == (
        "sky_tonight",
        3,
        1,
        4,
        0.75,
    )


def test_wrong_claims_cover_only_the_last_7_days(session: Session) -> None:
    _claim(session, "sky_tonight", TODAY - timedelta(days=1), "miss", "claimed 10 %, actual 80 %")
    _claim(session, "commute_verdict", TODAY - timedelta(days=9), "miss", "old", "a")
    _claim(session, "commute_verdict", TODAY - timedelta(days=2), "hit", "", "b")
    wrong = get_errata(Repository(session), TODAY).wrong
    assert [(w.kind, w.detail) for w in wrong] == [("sky_tonight", "claimed 10 %, actual 80 %")]


def test_line_is_none_without_a_miss_and_counts_otherwise(session: Session) -> None:
    assert errata_line([]) is None
    _claim(
        session, "sky_tonight", TODAY - timedelta(days=1), "miss", "claimed 10 % cloud, actual 80 %"
    )
    _claim(
        session,
        "commute_verdict",
        TODAY - timedelta(days=1),
        "miss",
        "claimed 24 min, actual 40 min",
    )
    _claim(session, "cheapest_hours", TODAY - timedelta(days=1), "miss", "x")
    line = errata_line(get_errata(Repository(session), TODAY).wrong)
    assert line is not None
    assert line.startswith("3 claims wrong this week: ")
    assert "commute: claimed 24 min, actual 40 min" in line


def test_card_hit_rate_needs_ten_graded_claims(session: Session) -> None:
    for i in range(9):
        _claim(session, "sky_tonight", TODAY - timedelta(days=i + 1), "hit")
    assert card_hit_rates(Repository(session), TODAY) == {}
    _claim(session, "sky_tonight", TODAY - timedelta(days=10), "miss")
    assert card_hit_rates(Repository(session), TODAY) == {"sky": 0.9}


async def test_get_errata_endpoint(database_url: str, session: Session) -> None:
    _claim(session, "sky_tonight", TODAY - timedelta(days=1), "miss", "claimed 10 %, actual 80 %")
    app = _app(database_url, session)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        response = await client.get("/errata")
    assert response.status_code == 200
    body = response.json()
    assert body["kinds"] == [
        {
            "kind": "sky_tonight",
            "hits": 0,
            "misses": 1,
            "graded": 1,
            "hit_rate": 0.0,
            "enough_data": False,
        }
    ]
    assert body["wrong"][0]["subject_date"] == "2026-12-07"
    assert body["line"].startswith("1 claim wrong this week")
    app.state.engine.dispose()


async def test_get_errata_empty(database_url: str, session: Session) -> None:
    app = _app(database_url, session)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        body = (await client.get("/errata")).json()
    assert body == {"kinds": [], "wrong": [], "line": None}
    app.state.engine.dispose()
