from datetime import date

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.api.search import build_search
from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.search.query import search
from homeserver.store.repo import Repository, SearchDoc
from tests.helpers import T0, FixedClock


@pytest.fixture
def indexed(session: Session) -> Session:
    repo = Repository(session)
    repo.sync_search_source(
        "films",
        [
            SearchDoc("1", "Fyrtårnet", "En film om to vogtere", date(2026, 3, 1), "letterboxd"),
            SearchDoc("2", "Film om ål", "Små film-e", date(2026, 5, 1), "letterboxd"),
            SearchDoc("3", "Brødre", "", None, "letterboxd"),
        ],
    )
    repo.sync_search_source(
        "todoist",
        [
            SearchDoc("a", "Køb fyrtårn til mor", "gave", date(2026, 4, 1), None),
            SearchDoc("b", "Ring til tandlæge", "", date(2026, 6, 1), None),
            SearchDoc("c", "Weird <b>tag</b> & stuff", "", date(2026, 6, 2), None),
        ],
    )
    session.flush()
    return session


def titles(result: dict[str, object], source: str | None = None) -> list[str]:
    out: list[str] = []
    for g in result["groups"]:  # type: ignore[attr-defined]
        if source in (None, g["source"]):
            out += [r["title"] for r in g["results"]]
    return out


def test_stemming(indexed: Session) -> None:
    assert "Film om ål" in titles(search(indexed, "films"))  # film / films / film-e


def test_accents_either_way(indexed: Session) -> None:
    assert "Fyrtårnet" in titles(search(indexed, "fyrtarn"))
    assert "Brødre" in titles(search(indexed, "brodre"))
    assert "Brødre" in titles(search(indexed, "brødre"))


def test_one_letter_typo(indexed: Session) -> None:
    assert "Ring til tandlæge" in titles(search(indexed, "tandlaeke"))
    assert "Fyrtårnet" in titles(search(indexed, "fyrtaarnet"))


def test_source_filter_and_grouping(indexed: Session) -> None:
    result = search(indexed, "fyrtårn")
    assert {g["source"] for g in result["groups"]} == {"films", "todoist"}
    only = search(indexed, "fyrtårn", source="todoist")
    assert [g["source"] for g in only["groups"]] == ["todoist"]
    assert titles(only) == ["Køb fyrtårn til mor"]


def test_newest_first_and_limit(indexed: Session) -> None:
    result = search(indexed, "film", source="films")
    assert titles(result)[0] == "Film om ål"  # 2026-05 before 2026-03
    limited = search(indexed, "film", source="films", limit=1)
    group = limited["groups"][0]
    assert len(group["results"]) == 1
    assert group["total"] >= 2


def test_snippet_marks_matches_and_escapes(indexed: Session) -> None:
    hit = search(indexed, "vogtere")["groups"][0]["results"][0]
    assert "<mark>vogtere</mark>" in hit["snippet"]
    assert hit["page"] == "letterboxd"
    assert hit["day"] == "2026-03-01"
    weird = search(indexed, "tag", source="todoist")["groups"][0]["results"][0]
    assert "<b>" not in weird["snippet"]
    assert "<mark>tag</mark>" in weird["snippet"]
    assert "&amp; stuff" in weird["snippet"]


@pytest.mark.parametrize(
    "q", ["", " ", "a", "'", "&|!:*", "foo & (", "'; DROP TABLE x; --", "\\", "<->"]
)
def test_short_and_special_queries_are_safe(indexed: Session, q: str) -> None:
    result = search(indexed, q)
    assert result["groups"] == [] or isinstance(result["groups"], list)
    assert search(indexed, "fyrtårn")["total"] > 0  # table still there


def test_empty_query_is_empty(indexed: Session) -> None:
    assert search(indexed, "") == {"query": "", "total": 0, "groups": []}
    assert search(indexed, "x") == {"query": "x", "total": 0, "groups": []}


async def test_rest_endpoint(database_url: str, indexed: Session) -> None:
    app: FastAPI = create_app(
        Settings(database_url=database_url, home_lat=55.68, home_lon=12.57), clock=FixedClock(T0)
    )
    app.dependency_overrides[get_repo] = lambda: Repository(indexed)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        ok = await client.get("/search", params={"q": "fyrtårn", "source": "films"})
        empty = await client.get("/search", params={"q": ""})
        missing = await client.get("/search")
        bad = await client.get("/search", params={"q": "film", "limit": 0})
    assert ok.status_code == 200
    assert ok.json()["groups"][0]["source"] == "films"
    assert empty.status_code == 200 and empty.json()["groups"] == []
    assert missing.status_code == 200
    assert bad.status_code == 422


def test_build_search_matches_function(indexed: Session) -> None:
    assert build_search(Repository(indexed), "fyrtårn", None, 20) == search(indexed, "fyrtårn")
