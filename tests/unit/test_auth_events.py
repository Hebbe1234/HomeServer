from datetime import timedelta

from homeserver.core.auth_events import KEEP, MAX_PER_MINUTE, AuthEventRecorder
from tests.helpers import T0
from tests.unit.auth_helpers import FakeRepo, open_repo_for
from tests.unit.test_auth_middleware import OUTSIDE, auth, build, client


def recorder(repo: FakeRepo) -> AuthEventRecorder:
    return AuthEventRecorder(lambda: open_repo_for(repo))


def test_an_event_is_stored_with_who_what_and_why() -> None:
    repo = FakeRepo()
    assert recorder(repo).record(
        T0, "denied", "203.0.113.9", path="/today", reason="missing credentials", status=401
    )
    (event,) = repo.events
    assert event["event"] == "denied"
    assert event["client"] == "203.0.113.9"
    assert event["status"] == 401
    assert repo.commits == 1


def test_a_scanner_cannot_fill_the_database() -> None:
    repo = FakeRepo()
    rec = recorder(repo)
    for _ in range(MAX_PER_MINUTE + 50):
        rec.record(T0, "denied", "203.0.113.9")
    assert len(repo.events) == MAX_PER_MINUTE
    assert rec.record(T0 + timedelta(minutes=1), "denied", "203.0.113.9")


def test_old_events_are_pruned_at_most_once_an_hour() -> None:
    repo = FakeRepo()
    rec = recorder(repo)
    rec.record(T0, "denied", "x")
    rec.record(T0 + timedelta(minutes=5), "denied", "x")
    rec.record(T0 + timedelta(hours=1, minutes=1), "denied", "x")
    assert repo.pruned == [T0 - KEEP, T0 + timedelta(hours=1, minutes=1) - KEEP]


def test_a_broken_database_never_breaks_the_request() -> None:
    def broken() -> object:  # the factory itself explodes
        raise RuntimeError("db down")

    assert AuthEventRecorder(broken).record(T0, "denied", "x") is False  # type: ignore[arg-type]


async def test_denied_requests_are_recorded_without_the_credential() -> None:
    repo = FakeRepo()
    async with client(build(repo), OUTSIDE) as c:
        r = await c.get("/ping", headers=auth("hs_tok.supersecretvalue"))
    assert r.status_code == 401
    (event,) = repo.events
    assert event["event"] == "denied"
    assert event["status"] == 401
    assert "supersecretvalue" not in repr(event)


async def test_allowed_requests_record_nothing() -> None:
    repo = FakeRepo()
    token = repo.add("read")
    async with client(build(repo), OUTSIDE) as c:
        assert (await c.get("/ping", headers=auth(token))).status_code == 200
    assert repo.events == []
