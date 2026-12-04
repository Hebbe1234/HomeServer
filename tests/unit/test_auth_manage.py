"""Token and session management for the signed-in owner (the Access page in the web app)."""

from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.unit.test_auth_signin import CSRF, Env, sign_in


@pytest.fixture
def env(tmp_path: Path) -> Env:
    return Env(tmp_path)


async def test_a_signed_in_owner_lists_tokens_without_secrets(env: Env) -> None:
    token = env.repo.add("read", name="laptop")
    async with env.client() as c:
        await sign_in(env, c)
        body = (await c.get("/auth/tokens")).json()
    (row,) = body["tokens"]
    assert (row["name"], row["scope"], row["active"]) == ("laptop", "read", True)
    assert row["last_used_at"] is None
    assert token not in str(body)
    assert "secret_hash" not in row
    assert "hash" not in str(row).lower()


async def test_revoking_a_token_cuts_it_off_on_the_next_request(env: Env) -> None:
    token = env.repo.add("read", name="phone")
    (token_id,) = env.repo.rows
    async with env.client() as other:
        assert (
            await other.get("/openapi.json", headers={"Authorization": f"Bearer {token}"})
        ).status_code == 200
    async with env.client() as c:
        await sign_in(env, c)
        assert (await c.delete(f"/auth/tokens/{token_id}")).status_code == 403  # needs CSRF
        assert (await c.delete(f"/auth/tokens/{token_id}", headers=CSRF)).status_code == 204
        assert (await c.delete(f"/auth/tokens/{token_id}", headers=CSRF)).status_code == 404
    async with env.client() as other:
        assert (
            await other.get("/openapi.json", headers={"Authorization": f"Bearer {token}"})
        ).status_code == 401
    assert "token_revoked" in [e["event"] for e in env.repo.events]


async def test_sessions_list_marks_the_current_one_and_hides_ids(env: Env) -> None:
    async with env.client() as phone, env.client() as laptop:
        await sign_in(env, phone)
        await sign_in(env, laptop)
        body = (await laptop.get("/auth/sessions")).json()
    assert len(body["sessions"]) == 2
    assert [s["current"] for s in body["sessions"]].count(True) == 1
    for session in body["sessions"]:
        assert session["email"] == "owner@example.com"
        assert len(session["ref"]) == 12
    stored = next(iter(env.repo.sessions))
    assert stored not in str(body)  # only a short reference, never the stored hash


async def test_one_session_can_be_revoked_by_its_reference(env: Env) -> None:
    async with env.client() as phone, env.client() as laptop:
        await sign_in(env, phone)
        await sign_in(env, laptop)
        sessions = (await laptop.get("/auth/sessions")).json()["sessions"]
        other = next(s for s in sessions if not s["current"])
        assert (
            await laptop.delete(f"/auth/sessions/{other['ref']}", headers=CSRF)
        ).status_code == 204
        assert (
            await laptop.delete(f"/auth/sessions/{other['ref']}", headers=CSRF)
        ).status_code == 404
        assert (await phone.get("/openapi.json")).status_code == 401  # the revoked one is out
        assert (await laptop.get("/openapi.json")).status_code == 200


async def test_management_needs_a_browser_session_not_a_token_or_the_lan(env: Env) -> None:
    token = env.repo.add("write:destructive", name="script")
    async with env.client(("10.0.0.50", 4000)) as lan:
        assert (await lan.get("/auth/tokens")).status_code == 401
        assert (await lan.delete("/auth/tokens/x", headers=CSRF)).status_code == 401
    async with env.client() as c:
        headers = {"Authorization": f"Bearer {token}"}
        assert (await c.get("/auth/tokens", headers=headers)).status_code == 401
        assert (await c.get("/auth/sessions", headers=headers)).status_code == 401
        assert (
            await c.delete("/auth/sessions/abcdefabcdef", headers={**headers, **CSRF})
        ).status_code == 401


async def test_the_owner_creates_a_feed_url_that_opens_only_the_feed(env: Env) -> None:
    async with env.client() as c:
        await sign_in(env, c)
        assert (await c.post("/auth/feed-token")).status_code == 403  # needs CSRF
        r = await c.post("/auth/feed-token", headers=CSRF)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    path = r.json()["path"]
    assert path.startswith("/feed/calendar.ics?token=hs_")
    assert r.json()["podcast_path"].startswith("/brief/feed.xml?token=hs_")
    (row,) = env.repo.rows.values()
    assert row.scope == "feed:read" and row.name.startswith("calendar-feed-")
    assert r.json()["token"] not in str(env.repo.rows)
    async with env.client() as phone:
        assert (await phone.get(path)).status_code != 401  # past auth (no DB in this fake)
        assert (await phone.get("/openapi.json")).status_code == 401
    assert "feed_token_created" in [e["event"] for e in env.repo.events]


async def test_rotating_the_feed_url_revokes_the_old_one(env: Env) -> None:
    async with env.client() as c:
        await sign_in(env, c)
        old = (await c.post("/auth/feed-token", headers=CSRF)).json()["path"]
        new = (await c.post("/auth/feed-token", headers=CSRF)).json()["path"]
    assert old != new
    assert [r.revoked_at is None for r in env.repo.rows.values()].count(True) == 1
    async with env.client() as phone:
        assert (await phone.get(old)).status_code == 401
        assert (await phone.get(new)).status_code != 401


async def test_a_revoked_feed_url_answers_401(env: Env) -> None:
    async with env.client() as c:
        await sign_in(env, c)
        path = (await c.post("/auth/feed-token", headers=CSRF)).json()["path"]
        (token_id,) = env.repo.rows
        assert (await c.delete(f"/auth/tokens/{token_id}", headers=CSRF)).status_code == 204
    async with env.client() as phone:
        assert (await phone.get(path)).status_code == 401


async def test_feed_settings_show_which_kinds_the_feed_carries(tmp_path: Path) -> None:
    e = Env(tmp_path, feed_include_goals=False, feed_include_titles=True)
    async with e.client() as c:
        await sign_in(e, c)
        body = (await c.get("/auth/feed")).json()
    assert body == {"birthdays": True, "goals": False, "library": True, "titles": True}


async def test_feed_management_needs_a_browser_session(env: Env) -> None:
    async with env.client(("10.0.0.50", 4000)) as lan:
        assert (await lan.get("/auth/feed")).status_code == 401
        assert (await lan.post("/auth/feed-token", headers=CSRF)).status_code == 401


def _day(day: str, token: str, sensitivity: str, calls: int) -> SimpleNamespace:
    return SimpleNamespace(
        day=date.fromisoformat(day), token_name=token, sensitivity=sensitivity, calls=calls
    )


async def test_exposure_lists_the_week_per_token_and_flags_a_five_fold_jump(env: Env) -> None:
    today = env.clock.now().date()
    d = lambda n: str(today - timedelta(days=n))  # noqa: E731
    env.repo.daily = [
        _day(d(1), "claude", "financial", 30),
        _day(d(2), "claude", "health", 3),
        _day(d(10), "claude", "financial", 4),  # baseline: 4 over 4 weeks = 1 a week
        _day(d(12), "claude", "health", 8),  # baseline 2 a week, 3 this week: no jump
        _day(d(1), "laptop", "public", 2),  # no history: not a spike
    ]
    async with env.client() as c:
        assert (await c.get("/auth/exposure")).status_code == 401
        await sign_in(env, c)
        body = (await c.get("/auth/exposure")).json()
    by = {t["token"]: t for t in body["tokens"]}
    assert by["claude"]["spike"] is True
    levels = {x["sensitivity"]: x for x in by["claude"]["levels"]}
    assert levels["financial"] == {"sensitivity": "financial", "calls": 30, "spike": True}
    assert levels["health"]["spike"] is False
    assert by["laptop"]["spike"] is False
    assert "args" not in str(body) and "hash" not in str(body)
