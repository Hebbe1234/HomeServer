"""The feed:read token: valid only as ?token= on the ICS route, and nothing else works there."""

import logging
from datetime import timedelta

import pytest

from homeserver.core.auth import FEED_PATH, AuthScope
from homeserver.core.logging import RedactTokenFilter
from tests.helpers import T0
from tests.unit.auth_helpers import FakeRepo
from tests.unit.test_auth_middleware import OUTSIDE, auth, build, client


def test_feed_scope_parses_and_sits_below_read() -> None:
    assert AuthScope.parse("feed:read") is AuthScope.FEED_READ
    assert AuthScope.FEED_READ.label == "feed:read"
    assert AuthScope.FEED_READ < AuthScope.READ


async def test_feed_token_works_on_the_feed_route_by_query() -> None:
    repo = FakeRepo()
    token = repo.add("feed:read")
    async with client(build(repo)) as c:
        r = await c.get(FEED_PATH, params={"token": token})
    assert r.status_code == 200 and r.json() == {"ok": "feed"}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/ping"),
        ("POST", "/do"),
        ("DELETE", "/rm"),
        ("POST", "/mcp"),
        ("GET", "/feed/other.ics"),
        ("GET", "/feed/calendar.ics/extra"),
        ("GET", "/feed/calendar.icsx"),
    ],
)
async def test_feed_token_is_rejected_on_every_other_route(method: str, path: str) -> None:
    repo = FakeRepo()
    token = repo.add("feed:read")
    async with client(build(repo)) as c:
        by_query = await c.request(method, path, params={"token": token})
        by_bearer = await c.request(method, path, headers=auth(token))
    assert by_query.status_code == 401
    assert by_bearer.status_code == 401


async def test_feed_token_is_not_accepted_as_a_bearer_on_the_feed_route() -> None:
    repo = FakeRepo()
    token = repo.add("feed:read")
    async with client(build(repo)) as c:
        r = await c.get(FEED_PATH, headers=auth(token))
    assert r.status_code == 401


async def test_feed_token_only_grants_the_feed_route_even_with_a_second_query_trick() -> None:
    repo = FakeRepo()
    token = repo.add("feed:read")
    async with client(build(repo)) as c:
        r = await c.post(FEED_PATH, params={"token": token})
        r2 = await c.get("/ping", params={"token": token, "x": FEED_PATH})
    assert r.status_code == 401
    assert r2.status_code == 401


@pytest.mark.parametrize("scope", ["read", "write:additive", "write:destructive", "admin"])
async def test_normal_tokens_are_not_accepted_via_query_string(scope: str) -> None:
    repo = FakeRepo()
    token = repo.add(scope)
    async with client(build(repo)) as c:
        feed = await c.get(FEED_PATH, params={"token": token})
        other = await c.get("/ping", params={"token": token})
        header = await c.get(FEED_PATH, headers=auth(token))
    assert feed.status_code == 401
    assert other.status_code == 401
    assert header.status_code == 200  # normal bearer auth is untouched


async def test_revoked_expired_unknown_and_wrong_feed_tokens_are_401() -> None:
    repo = FakeRepo()
    revoked = repo.add("feed:read", name="r", revoked_at=T0)
    expired = repo.add("feed:read", name="e", expires_at=T0 - timedelta(seconds=1))
    good = repo.add("feed:read", name="g")
    wrong = good[:-3] + "xxx"
    unknown = "hs_deadbeef_" + "a" * 43
    async with client(build(repo)) as c:
        for bad in (revoked, expired, wrong, unknown, "", "junk"):
            r = await c.get(FEED_PATH, params={"token": bad})
            assert r.status_code == 401, bad
        assert (await c.get(FEED_PATH, params={"token": good})).status_code == 200


async def test_a_bad_query_token_does_not_fall_back_to_the_lan_rule() -> None:
    repo = FakeRepo()
    async with client(build(repo), ("10.0.0.50", 5000)) as c:
        assert (await c.get(FEED_PATH)).status_code == 200  # LAN without token: as before
        assert (await c.get(FEED_PATH, params={"token": "hs_aaaa_zzzz"})).status_code == 401
        assert (await c.get("/ping", params={"token": "hs_aaaa_zzzz"})).status_code == 200


async def test_failed_feed_tokens_are_rate_limited_and_lock_out_a_good_one() -> None:
    repo = FakeRepo()
    good = repo.add("feed:read")
    async with client(build(repo), OUTSIDE) as c:
        for _ in range(10):
            assert (await c.get(FEED_PATH, params={"token": "hs_aaaa_zzzz"})).status_code == 401
        locked = await c.get(FEED_PATH, params={"token": good})
    assert locked.status_code == 429
    assert "retry-after" in locked.headers


async def test_feed_token_never_reaches_logs_or_audit_events(
    caplog: pytest.LogCaptureFixture,
) -> None:
    repo = FakeRepo()
    feed = repo.add("feed:read", name="f")
    secret = feed.rsplit("_", 1)[1]
    normal = repo.add("read", name="n")
    with caplog.at_level(logging.DEBUG):
        async with client(build(repo)) as c:
            await c.get(FEED_PATH, params={"token": feed})
            await c.get("/ping", params={"token": feed})  # denied, logged
            await c.get(FEED_PATH, params={"token": normal})  # denied, logged
    logged = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("homeserver"))
    assert "auth_denied" in logged
    events = repr(repo.events)
    for text in (logged, events):
        assert secret not in text
        assert feed not in text
        assert normal not in text


def _access_record(path: str) -> logging.LogRecord:
    return logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("10.0.0.5:1234", "GET", path, "1.1", 200),
        None,
    )


def test_access_log_filter_redacts_the_token_parameter() -> None:
    record = _access_record("/feed/calendar.ics?token=hs_ab12_SECRETSECRET&x=1&Token=zzz")
    assert RedactTokenFilter().filter(record) is True
    out = record.getMessage()
    assert "SECRETSECRET" not in out and "zzz" not in out
    assert "token=REDACTED" in out and "x=1" in out
    assert "/feed/calendar.ics" in out


def test_access_log_filter_leaves_other_records_alone() -> None:
    plain = _access_record("/today?day=1")
    RedactTokenFilter().filter(plain)
    assert "/today?day=1" in plain.getMessage()
    other = logging.LogRecord("x", logging.INFO, __file__, 1, "token=abc %s", ("a",), None)
    RedactTokenFilter().filter(other)
    assert other.getMessage() == "token=REDACTED a"


PODCAST_ROUTES = ["/brief/feed.xml", "/brief/audio/2026-11-30.mp3"]


@pytest.mark.parametrize("path", PODCAST_ROUTES)
async def test_feed_token_opens_the_podcast_routes_by_query(path: str) -> None:
    repo = FakeRepo()
    token = repo.add("feed:read")
    async with client(build(repo)) as c:
        r = await c.get(path, params={"token": token})
        bad = await c.get(path, params={"token": "hs_nope_nope"})
    assert r.status_code == 200
    assert bad.status_code == 401


@pytest.mark.parametrize(
    "path", ["/brief", "/brief/audio/x.mp3", "/brief/audio/2026-11-30.mp3/x", "/brief/feed.xml/x"]
)
async def test_feed_token_is_rejected_on_other_brief_routes(path: str) -> None:
    repo = FakeRepo()
    token = repo.add("feed:read")
    async with client(build(repo)) as c:
        r = await c.get(path, params={"token": token})
    assert r.status_code == 401
