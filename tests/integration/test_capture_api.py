import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.api.capture import get_repo
from homeserver.core import tokens
from homeserver.core.config import Settings
from homeserver.main import create_app
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


def make_app(
    database_url: str, session: Session, clock: FixedClock | None = None, **extra: object
) -> Iterator[FastAPI]:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57, **extra)  # type: ignore[arg-type]
    app = create_app(settings, clock=clock or FixedClock(NOW))
    app.dependency_overrides[get_repo] = lambda: Repository(session)

    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield Repository(session)

    app.state.open_repo = open_repo
    yield app
    app.state.engine.dispose()


@pytest.fixture
def app(database_url: str, session: Session) -> Iterator[FastAPI]:
    yield from make_app(database_url, session)


def client(app: FastAPI, addr: tuple[str, int] = ("127.0.0.1", 1)) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, client=addr)
    return httpx.AsyncClient(transport=transport, base_url="http://localhost")


def count(session: Session) -> int:
    return int(session.execute(text("SELECT count(*) FROM capture")).scalar_one())


async def test_a_link_share_is_stored_and_listed(app: FastAPI, session: Session) -> None:
    async with client(app) as c:
        r = await c.post("/capture", json={"url": "https://example.com/a", "app": "Safari"})
        assert r.status_code == 201
        body = r.json()
        assert (body["kind"], body["status"], body["app"]) == ("link", "new", "Safari")
        listed = (await c.get("/capture")).json()["items"]
    assert [i["id"] for i in listed] == [body["id"]]
    assert count(session) == 1


async def test_text_without_url_is_a_text_item(app: FastAPI) -> None:
    async with client(app) as c:
        r = await c.post("/capture", json={"text": "  buy milk  "})
    assert r.status_code == 201
    assert (r.json()["kind"], r.json()["text"], r.json()["url"]) == ("text", "buy milk", None)


async def test_url_with_text_is_a_link_keeping_the_text(app: FastAPI) -> None:
    async with client(app) as c:
        r = await c.post("/capture", json={"url": "http://x.dk/", "text": "nice read"})
    assert (r.json()["kind"], r.json()["text"]) == ("link", "nice read")


@pytest.mark.parametrize(
    "url", ["ftp://x.dk/a", "javascript:alert(1)", "file:///etc/passwd", "x.dk/a", "https://"]
)
async def test_bad_url_scheme_is_rejected(app: FastAPI, session: Session, url: str) -> None:
    async with client(app) as c:
        assert (await c.post("/capture", json={"url": url})).status_code == 422
    assert count(session) == 0


@pytest.mark.parametrize("body", [{}, {"text": ""}, {"text": "   ", "url": " "}, {"app": "x"}])
async def test_empty_body_is_rejected(app: FastAPI, session: Session, body: dict[str, str]) -> None:
    async with client(app) as c:
        assert (await c.post("/capture", json=body)).status_code == 422
    assert count(session) == 0


async def test_text_size_limit(app: FastAPI, session: Session) -> None:
    async with client(app) as c:
        assert (await c.post("/capture", json={"text": "a" * 10_000})).status_code == 201
        assert (await c.post("/capture", json={"text": "a" * 10_001})).status_code == 422
    assert count(session) == 1


async def test_duplicate_url_within_24h_returns_the_existing_item(
    database_url: str, session: Session
) -> None:
    clock = FixedClock(NOW)
    app = next(make_app(database_url, session, clock=clock))
    async with client(app) as c:
        first = await c.post("/capture", json={"url": "https://example.com/a"})
        clock.advance(timedelta(hours=23))
        again = await c.post("/capture", json={"url": "https://example.com/a", "app": "Other"})
        assert again.status_code == 200
        assert again.json()["id"] == first.json()["id"]
        assert count(session) == 1
        clock.advance(timedelta(hours=2))
        later = await c.post("/capture", json={"url": "https://example.com/a"})
        assert later.status_code == 201
        assert later.json()["id"] != first.json()["id"]
    assert count(session) == 2


async def test_list_filters_by_status_and_is_newest_first(app: FastAPI, session: Session) -> None:
    async with client(app) as c:
        a = (await c.post("/capture", json={"text": "one"})).json()["id"]
        b = (await c.post("/capture", json={"text": "two"})).json()["id"]
        session.execute(text("UPDATE capture SET status='archived' WHERE id=:i"), {"i": a})
        every = [i["id"] for i in (await c.get("/capture")).json()["items"]]
        new = [i["id"] for i in (await c.get("/capture?status=new")).json()["items"]]
        assert (await c.get("/capture?status=bogus")).status_code == 422
    assert every == [b, a]
    assert new == [b]


async def test_rate_limited_per_caller(app: FastAPI, session: Session) -> None:
    async with client(app) as c:
        codes = [(await c.post("/capture", json={"text": f"n{i}"})).status_code for i in range(35)]
        assert codes[:30] == [201] * 30
        assert set(codes[30:]) == {429}
    async with client(app, ("127.0.0.2", 1)) as other:
        assert (await other.post("/capture", json={"text": "x"})).status_code == 201


def add_token(session: Session, scope: str) -> str:
    new = tokens.generate()
    Repository(session).create_api_token(
        token_id=new.token_id,
        name=f"t-{scope}",
        scope=scope,
        secret_hash=new.secret_hash,
        created_at=NOW,
        expires_at=None,
    )
    return new.token


async def test_scope_enforcement(database_url: str, session: Session) -> None:
    app = next(make_app(database_url, session, auth_enforce=True))
    reader = {"Authorization": f"Bearer {add_token(session, 'read')}"}
    writer = {"Authorization": f"Bearer {add_token(session, 'write:additive')}"}
    wan = ("203.0.113.9", 1)
    async with client(app, wan) as c:
        assert (await c.post("/capture", json={"text": "x"})).status_code == 401
        assert (await c.get("/capture")).status_code == 401
        assert (await c.post("/capture", json={"text": "x"}, headers=reader)).status_code == 403
        assert (await c.get("/capture", headers=reader)).status_code == 200
        assert (await c.post("/capture", json={"text": "x"}, headers=writer)).status_code == 201
    assert count(session) == 1


async def test_captures_are_searchable_and_a_link_is_archived(
    database_url: str, session: Session
) -> None:
    from homeserver.search.query import search

    calls: list[tuple[int, str]] = []

    async def fake_archiver(capture_id: int, url: str) -> None:
        calls.append((capture_id, url))
        Repository(session).set_capture_archive(capture_id, "failed", None, "HTTP 500")

    for app in make_app(database_url, session):
        app.state.capture_archiver = fake_archiver
        async with client(app) as c:
            await c.post("/capture", json={"text": "remember the zebrafinch nest", "app": "Notes"})
            link = (await c.post("/capture", json={"url": "https://example.com/okapi"})).json()
            listed = (await c.get("/capture")).json()["items"]
    assert calls == [(link["id"], "https://example.com/okapi")]
    by_id = {i["id"]: i for i in listed}
    assert by_id[link["id"]]["archive_status"] == "failed"
    assert by_id[link["id"]]["archive_error"] == "HTTP 500"
    found = search(session, "zebrafinch")
    assert found["groups"][0]["source"] == "capture"
    assert "zebrafinch" in found["groups"][0]["results"][0]["title"]
    assert search(session, "okapi")["total"] == 1
    snippet = search(session, "zebrafinch")["groups"][0]["results"][0]["snippet"]
    assert "Notes" in snippet or "shared" in snippet


def test_share_mapping_prefers_url_and_keeps_title_as_text() -> None:
    from homeserver.api.capture import share_to_capture

    c = share_to_capture(title="Nice", text="look", url="https://x.dk/a")
    assert (c.url, c.text, c.app) == ("https://x.dk/a", "Nice\nlook", "share")


def test_share_mapping_finds_a_link_in_the_text_field() -> None:
    # Android Chrome puts the page address in `text`, not `url`
    from homeserver.api.capture import share_to_capture

    c = share_to_capture(title="Page", text="https://x.dk/a", url="")
    assert (c.url, c.text) == ("https://x.dk/a", "Page")
    c = share_to_capture(title="", text="read this https://x.dk/b now", url="")
    assert (c.url, c.text) == ("https://x.dk/b", "read this https://x.dk/b now")


def test_share_mapping_text_only_and_bad_url() -> None:
    from homeserver.api.capture import share_to_capture

    c = share_to_capture(title="", text="buy milk", url="javascript:alert(1)")
    assert (c.url, c.text) == (None, "buy milk")


async def test_share_form_post_creates_a_capture_and_redirects(
    app: FastAPI, session: Session
) -> None:
    async with client(app) as c:
        r = await c.post("/share", data={"title": "T", "text": "https://x.dk/s", "url": ""})
        assert r.status_code == 303
        assert r.headers["location"] == "/"
        items = (await c.get("/capture")).json()["items"]
    assert [(i["url"], i["text"], i["app"]) for i in items] == [("https://x.dk/s", "T", "share")]


async def test_share_with_nothing_usable_redirects_without_storing(
    app: FastAPI, session: Session
) -> None:
    async with client(app) as c:
        r = await c.post("/share", data={"title": " ", "text": "", "url": ""})
    assert r.status_code == 303
    assert count(session) == 0


TODOIST_TASKS = "https://api.todoist.com/api/v1/tasks"


def status_of(session: Session, capture_id: int) -> str:
    return str(
        session.execute(
            text("SELECT status FROM capture WHERE id=:i"), {"i": capture_id}
        ).scalar_one()
    )


@pytest.mark.parametrize(("action", "status"), [("dismiss", "dismissed"), ("archive", "archived")])
async def test_dismiss_and_archive_leave_the_new_list(
    app: FastAPI, session: Session, action: str, status: str
) -> None:
    async with client(app) as c:
        keep = (await c.post("/capture", json={"text": "keep"})).json()["id"]
        gone = (await c.post("/capture", json={"text": "gone"})).json()["id"]
        r = await c.post(f"/capture/{gone}/{action}")
        assert r.status_code == 200
        assert r.json()["status"] == status
        new = [i["id"] for i in (await c.get("/capture?status=new")).json()["items"]]
        again = await c.post(f"/capture/{gone}/{action}")
    assert new == [keep]
    assert again.status_code == 409
    assert status_of(session, gone) == status


async def test_unknown_item_is_404(app: FastAPI) -> None:
    async with client(app) as c:
        for action in ("dismiss", "archive", "task"):
            assert (await c.post(f"/capture/999/{action}")).status_code == 404


async def test_make_task_creates_a_todoist_task_and_marks_the_item(
    database_url: str, session: Session
) -> None:
    app = next(make_app(database_url, session, todoist_token=SecretStr("tok")))
    async with client(app) as c:
        link = (
            await c.post("/capture", json={"url": "https://example.com/x", "text": "Read this"})
        ).json()
        with respx.mock:
            route = respx.post(TODOIST_TASKS).respond(200, json={"id": "77"})
            r = await c.post(f"/capture/{link['id']}/task")
        body = json.loads(route.calls.last.request.content)
        assert route.calls.last.request.headers["Authorization"] == "Bearer tok"
        new = (await c.get("/capture?status=new")).json()["items"]
    assert r.status_code == 200
    assert r.json()["status"] == "task"
    assert body == {"content": "Read this", "description": "https://example.com/x"}
    assert new == []
    assert status_of(session, link["id"]) == "task"


async def test_make_task_from_a_bare_link_uses_the_url_as_content(
    database_url: str, session: Session
) -> None:
    app = next(make_app(database_url, session, todoist_token=SecretStr("tok")))
    async with client(app) as c:
        link = (await c.post("/capture", json={"url": "https://example.com/y"})).json()
        with respx.mock:
            route = respx.post(TODOIST_TASKS).respond(200, json={"id": "78"})
            await c.post(f"/capture/{link['id']}/task")
    assert json.loads(route.calls.last.request.content) == {
        "content": "https://example.com/y",
        "description": "https://example.com/y",
    }


async def test_make_task_failure_leaves_the_item_unchanged(
    database_url: str, session: Session
) -> None:
    app = next(make_app(database_url, session, todoist_token=SecretStr("tok")))
    async with client(app) as c:
        note = (await c.post("/capture", json={"text": "buy milk"})).json()
        with respx.mock:
            respx.post(TODOIST_TASKS).respond(500)
            r = await c.post(f"/capture/{note['id']}/task")
    assert r.status_code == 502
    assert status_of(session, note["id"]) == "new"


async def test_make_task_without_a_token_is_503(app: FastAPI, session: Session) -> None:
    async with client(app) as c:
        note = (await c.post("/capture", json={"text": "buy milk"})).json()
        r = await c.post(f"/capture/{note['id']}/task")
    assert r.status_code == 503
    assert status_of(session, note["id"]) == "new"
