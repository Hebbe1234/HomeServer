"""Fakes for the auth tests: an in-memory token store behind the same repo interface."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

from homeserver.core import tokens
from homeserver.store.repo import ApiToken, AuthSession
from tests.helpers import T0


class FakeRepo:
    def __init__(self) -> None:
        self.rows: dict[str, ApiToken] = {}
        self.commits = 0
        self.sessions: dict[str, AuthSession] = {}
        self.events: list[dict[str, Any]] = []
        self.pruned: list[datetime] = []
        self.daily: list[Any] = []
        self.session = SimpleNamespace(commit=self._commit)

    def _commit(self) -> None:
        self.commits += 1

    def add(
        self,
        scope: str = "read",
        *,
        name: str = "t",
        expires_at: datetime | None = None,
        revoked_at: datetime | None = None,
    ) -> str:
        new = tokens.generate()
        self.rows[new.token_id] = ApiToken(
            new.token_id,
            name,
            scope,
            new.secret_hash,
            T0,
            expires_at if expires_at is not None else T0 + timedelta(days=90),
            None,
            revoked_at,
        )
        return new.token

    def get_api_token(self, token_id: str) -> ApiToken | None:
        return self.rows.get(token_id)

    def touch_api_token(self, token_id: str, at: datetime) -> None:
        row = self.rows[token_id]
        self.rows[token_id] = ApiToken(
            row.id,
            row.name,
            row.scope,
            row.secret_hash,
            row.created_at,
            row.expires_at,
            at,
            row.revoked_at,
        )

    def create_auth_session(
        self,
        *,
        session_hash: str,
        subject: str,
        email: str | None,
        now: datetime,
        expires_at: datetime,
    ) -> AuthSession:
        row = AuthSession(session_hash, subject, email, now, now, expires_at, None)
        self.sessions[session_hash] = row
        return row

    def get_auth_session(self, session_hash: str) -> AuthSession | None:
        return self.sessions.get(session_hash)

    def touch_auth_session(self, session_hash: str, now: datetime) -> None:
        row = self.sessions[session_hash]
        self.sessions[session_hash] = replace(row, last_seen_at=now)

    def revoke_auth_session(self, session_hash: str, at: datetime) -> None:
        row = self.sessions[session_hash]
        self.sessions[session_hash] = replace(row, revoked_at=row.revoked_at or at)

    def revoke_all_auth_sessions(self, at: datetime) -> int:
        count = 0
        for key, row in list(self.sessions.items()):
            if row.revoked_at is None:
                self.sessions[key] = replace(row, revoked_at=at)
                count += 1
        return count

    def create_api_token(
        self,
        *,
        token_id: str,
        name: str,
        scope: str,
        secret_hash: str,
        created_at: datetime,
        expires_at: datetime | None,
    ) -> None:
        self.rows[token_id] = ApiToken(
            token_id, name, scope, secret_hash, created_at, expires_at, None, None
        )

    def list_mcp_daily(self, since_day: Any) -> list[Any]:
        return [r for r in self.daily if r.day >= since_day]

    def list_api_tokens(self) -> list[ApiToken]:
        return sorted(self.rows.values(), key=lambda r: r.created_at)

    def revoke_api_token(self, name_or_id: str, at: datetime) -> bool:
        for key, row in self.rows.items():
            if name_or_id in (row.id, row.name) and row.revoked_at is None:
                self.rows[key] = replace(row, revoked_at=at)
                return True
        return False

    def list_auth_sessions(self, now: datetime) -> list[AuthSession]:
        return [s for s in self.sessions.values() if s.revoked_at is None and s.expires_at > now]

    def revoke_auth_session_ref(self, ref: str, at: datetime) -> bool:
        hits = [k for k, s in self.sessions.items() if k.startswith(ref) and s.revoked_at is None]
        if len(hits) != 1:
            return False
        self.revoke_auth_session(hits[0], at)
        return True

    def add_auth_event(self, **fields: Any) -> None:
        self.events.append(fields)

    def prune_auth_events(self, before: datetime) -> int:
        self.pruned.append(before)
        return 0

    def ping(self) -> bool:
        return True


def open_repo_for(repo: FakeRepo) -> Any:
    @contextmanager
    def open_repo() -> Any:
        yield repo

    return open_repo
