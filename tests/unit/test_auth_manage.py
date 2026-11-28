"""Token and session management for the signed-in owner (the Access page in the web app)."""

from pathlib import Path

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
