from collections.abc import Iterator
from datetime import UTC, datetime

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.films import get_repo
from homeserver.backlog import BacklogIssue, search_backlog
from homeserver.backlog_job import upsert_backlog
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.repo import Repository


def _t(day: int) -> datetime:
    return datetime(2026, 12, day, 9, tzinfo=UTC)


def _issue(number: int, title: str, body: str, **kw: object) -> BacklogIssue:
    base: dict[str, object] = {
        "number": number,
        "title": title,
        "body": body,
        "labels": ("idea",),
        "state": "open",
        "state_reason": None,
        "closed_at": None,
        "updated_at": _t(1),
    }
    return BacklogIssue(**{**base, **kw})  # type: ignore[arg-type]


def _seed(session: Session) -> Repository:
    repo = Repository(session)
    upsert_backlog(
        repo,
        [
            _issue(9201, "Film night dispatcher", "Pick a film and dispatch it to the TV."),
            _issue(
                9202,
                "Solar panel yield forecast",
                "Predict the roof yield from the weather.",
                state="closed",
                state_reason="not_planned",
                closed_at=_t(2),
            ),
            _issue(9203, "Grocery list push", "Send the weekly grocery list to the phone."),
        ],
    )
    session.flush()
    return repo


def test_rejected_idea_comes_first_with_fate_and_warning(session: Session) -> None:
    hits = search_backlog(_seed(session), "solar panel yield")
    assert hits[0].number == 9202
    assert hits[0].fate == "rejected 2026-12-02"
    assert hits[0].warning is not None and "#9202" in hits[0].warning
    assert 0 < hits[0].similarity <= 1


def test_no_match_gives_empty_list(session: Session) -> None:
    assert search_backlog(_seed(session), "quantum espresso scheduler") == []
    assert search_backlog(_seed(session), "   ") == []


def test_reworded_duplicate_ranks_right_issue_first(session: Session) -> None:
    hits = search_backlog(_seed(session), "dispatch a film evening")
    assert hits[0].number == 9201
    assert hits[0].warning is None and hits[0].fate == "open"


def test_limit(session: Session) -> None:
    hits = search_backlog(_seed(session), "film grocery yield list", limit=2)
    assert len(hits) == 2


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    app = create_app(Settings(database_url=database_url, home_lat=55.68, home_lon=12.57))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    yield app
    app.state.engine.dispose()


async def test_endpoint_returns_hits(app: FastAPI, session: Session) -> None:
    _seed(session)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as http:
        res = await http.get("/admin/backlog/search", params={"q": "solar panel yield"})
        empty = await http.get("/admin/backlog/search", params={"q": "quantum espresso"})
        missing = await http.get("/admin/backlog/search")
    assert res.status_code == 200
    first = res.json()["hits"][0]
    assert first["number"] == 9202 and first["fate"] == "rejected 2026-12-02" and first["warning"]
    assert empty.json() == {"hits": []}
    assert missing.status_code == 422
