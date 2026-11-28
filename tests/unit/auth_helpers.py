"""Fakes for the auth tests: an in-memory token store behind the same repo interface."""

from contextlib import contextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

from homeserver.core import tokens
from homeserver.store.repo import ApiToken
from tests.helpers import T0


class FakeRepo:
    def __init__(self) -> None:
        self.rows: dict[str, ApiToken] = {}
        self.commits = 0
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

    def ping(self) -> bool:
        return True


def open_repo_for(repo: FakeRepo) -> Any:
    @contextmanager
    def open_repo() -> Any:
        yield repo

    return open_repo
