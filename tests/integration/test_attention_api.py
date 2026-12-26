from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from homeserver.almanac import Entry
from homeserver.api import attention
from homeserver.api.weather import get_repo
from homeserver.core.config import Settings
from homeserver.guest_mode import ManualGuest, save_manual
from homeserver.main import create_app
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from homeserver.welfare_job import check
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)  # 13:00 in Copenhagen


def entry(ident: str, month: int, day: int) -> Entry:
    return Entry(
        ident,
        ident.title(),
        "https://x.dk",
        date(2026, 12, 1),
        {"month": month, "day": day},
        {},
        False,
    )


@pytest.fixture
def app(database_url: str, session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[FastAPI]:
    settings = Settings(
        database_url=database_url, home_lat=55.68, home_lon=12.57, welfare_enabled=True
    )
    app = create_app(settings, clock=FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)
    monkeypatch.setattr(attention, "get_entries", lambda: [])

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


async def get(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
        return await client.get("/attention")


def ids(r: httpx.Response) -> list[str]:
    return [i["id"] for i in r.json()["items"]]


def trip(session: Session, start: str, end: str) -> None:
    ev = {"id": "1", "summary": "Ferie", "start": start, "end": end, "all_day": True}
    Repository(session).upsert_record(
        Record("gcal", "event_snapshot", "s", {"events": [ev]}, NOW - timedelta(hours=6))
    )
    session.flush()


def welfare_nudge(session: Session, app: FastAPI) -> None:
    repo = Repository(session)
    repo.upsert_record(Record("checkin", "checkin", "d", {}, NOW - timedelta(hours=40)))
    check(repo, app.state.settings, FixedClock(NOW))


async def test_attention_empty_when_nothing_urgent(app: FastAPI) -> None:
    r = await get(app)
    assert r.status_code == 200
    assert r.json() == {"items": []}


async def test_attention_birthday_tomorrow(app: FastAPI, session: Session) -> None:
    Repository(session).add_person("Ada", 12, 12, 1990, None, NOW)
    Repository(session).add_person("Far", 12, 14, None, None, NOW)  # in 3 days: not urgent
    session.flush()
    body = (await get(app)).json()
    assert [(i["id"], i["topic"]) for i in body["items"]] == [("birthday", "me")]
    assert "Ada" in body["items"][0]["text"] and "tomorrow" in body["items"][0]["text"]


@pytest.mark.parametrize(("day", "expected"), [(18, ["almanac"]), (19, [])])
async def test_attention_almanac_due_in_7_days_but_not_8(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch, day: int, expected: list[str]
) -> None:
    monkeypatch.setattr(attention, "get_entries", lambda: [entry("tax", 12, day)])
    r = await get(app)
    assert ids(r) == expected
    if expected:
        assert r.json()["items"][0]["topic"] == "upkeep"
        assert "Tax" in r.json()["items"][0]["text"]


async def test_attention_reentry_before(app: FastAPI, session: Session) -> None:
    trip(session, "2026-12-12", "2026-12-15")
    body = (await get(app)).json()
    assert [(i["id"], i["topic"]) for i in body["items"]] == [("reentry", "upkeep")]
    assert "Ferie" in body["items"][0]["text"]


async def test_attention_arr_disk_warning(app: FastAPI, session: Session) -> None:
    repo = Repository(session)
    repo.upsert_record(Record("arr", "queue", "radarr", {"service": "radarr", "items": []}, NOW))
    repo.upsert_record(
        Record(
            "server",
            "metrics",
            "m",
            {"disks": [{"path": "/data", "used_bytes": 90, "total_bytes": 100}]},
            NOW,
        )
    )
    session.flush()
    body = (await get(app)).json()
    assert [(i["id"], i["topic"]) for i in body["items"]] == [("arr-disk", "home")]
    assert "90%" in body["items"][0]["text"]


async def disk_text(app: FastAPI, session: Session, used: int) -> str:
    repo = Repository(session)
    repo.upsert_record(Record("arr", "queue", "radarr", {"service": "radarr", "items": []}, NOW))
    repo.upsert_record(
        Record(
            "server",
            "metrics",
            "m",
            {"disks": [{"path": "/data", "used_bytes": used, "total_bytes": 1000}]},
            NOW,
        )
    )
    session.flush()
    return (await get(app)).json()["items"][0]["text"]


async def test_attention_arr_disk_rounds_half_up(app: FastAPI, session: Session) -> None:
    # Same as Math.round in the web's arrDiskText: 86.5 -> 87, not banker's 86.
    assert "87%" in await disk_text(app, session, 865)


async def test_attention_arr_disk_rounds_down_below_half(app: FastAPI, session: Session) -> None:
    assert "86%" in await disk_text(app, session, 864)


async def test_attention_welfare_nudge(app: FastAPI, session: Session) -> None:
    welfare_nudge(session, app)
    body = (await get(app)).json()
    assert [(i["id"], i["topic"]) for i in body["items"]] == [("welfare", "me")]


async def test_attention_order_most_urgent_first(
    app: FastAPI, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    trip(session, "2026-12-12", "2026-12-15")
    welfare_nudge(session, app)
    Repository(session).add_person("Ada", 12, 12, None, None, NOW)
    monkeypatch.setattr(attention, "get_entries", lambda: [entry("tax", 12, 15)])
    session.flush()
    assert ids(await get(app)) == ["reentry", "welfare", "birthday", "almanac"]


async def test_attention_one_source_failing_keeps_others(
    app: FastAPI, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    Repository(session).add_person("Ada", 12, 12, None, None, NOW)
    session.flush()

    def boom(*a: object, **k: object) -> None:
        raise RuntimeError("almanac down")

    monkeypatch.setattr(attention, "build_almanac", boom)
    r = await get(app)
    assert r.status_code == 200
    assert ids(r) == ["birthday"]


async def test_attention_guest_mode_drops_private_items(
    app: FastAPI, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    trip(session, "2026-12-12", "2026-12-15")
    welfare_nudge(session, app)
    Repository(session).add_person("Ada", 12, 12, None, None, NOW)
    monkeypatch.setattr(attention, "get_entries", lambda: [entry("tax", 12, 15)])
    save_manual(Repository(session), ManualGuest(True, NOW + timedelta(hours=8)), NOW)
    session.flush()
    # birthday, welfare and reentry are private cards (web/src/sensitivity.ts); almanac is public
    assert ids(await get(app)) == ["almanac"]


def library_loans(session: Session, titles: list[str], on_storygraph: list[str]) -> None:
    repo = Repository(session)
    loans = [{"id": t, "title": t, "due": "2026-12-30", "loan_date": "2026-12-10"} for t in titles]
    repo.upsert_record(
        Record(
            "library",
            "library_snapshot",
            "s",
            {"loans": loans, "reservations": []},
            NOW - timedelta(hours=1),
        )
    )
    for t in on_storygraph:
        repo.upsert_record(
            Record("storygraph", "book", t, {"title": t, "read_status": "currently-reading"}, NOW)
        )
    session.flush()


async def test_attention_names_loans_missing_from_storygraph(
    app: FastAPI, session: Session
) -> None:
    library_loans(session, ["Dune", "Piranesi", "Emma"], on_storygraph=["Emma"])
    body = (await get(app)).json()
    assert [(i["id"], i["topic"]) for i in body["items"]] == [("storygraph-shelf", "me")]
    text = body["items"][0]["text"]
    assert text.startswith("2 borrowed books aren't on StoryGraph yet")
    assert "Dune" in text and "Piranesi" in text and "Emma" not in text


async def test_attention_storygraph_singular_and_quiet(app: FastAPI, session: Session) -> None:
    library_loans(session, ["Dune"], on_storygraph=["Piranesi"])
    text = (await get(app)).json()["items"][0]["text"]
    assert text == "A borrowed book isn't on StoryGraph yet: Dune"
    library_loans(session, ["Dune"], on_storygraph=["Dune"])
    assert ids(await get(app)) == []


async def test_attention_storygraph_dropped_in_guest_mode(app: FastAPI, session: Session) -> None:
    library_loans(session, ["Dune"], on_storygraph=["Piranesi"])
    save_manual(Repository(session), ManualGuest(True, NOW + timedelta(hours=1)), NOW)
    session.flush()
    assert "storygraph-shelf" not in ids(await get(app))
