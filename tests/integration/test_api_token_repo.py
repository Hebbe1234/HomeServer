from datetime import timedelta

from sqlalchemy.orm import Session

from homeserver.core import tokens
from homeserver.store.repo import Repository
from tests.helpers import T0


def make(repo: Repository, name: str = "claude-code", scope: str = "read") -> str:
    new = tokens.generate()
    repo.create_api_token(
        token_id=new.token_id,
        name=name,
        scope=scope,
        secret_hash=new.secret_hash,
        created_at=T0,
        expires_at=T0 + timedelta(days=90),
    )
    return new.token_id


def test_create_get_list(session: Session) -> None:
    repo = Repository(session)
    token_id = make(repo)
    row = repo.get_api_token(token_id)
    assert row is not None
    assert (row.name, row.scope, row.revoked_at, row.last_used_at) == (
        "claude-code",
        "read",
        None,
        None,
    )
    assert "secret_hash" not in repr(row)
    assert [t.id for t in repo.list_api_tokens()] == [token_id]
    assert repo.get_api_token("nope") is None


def test_revoke_by_name_or_id_only_once(session: Session) -> None:
    repo = Repository(session)
    a, b = make(repo, "a"), make(repo, "b")
    assert repo.revoke_api_token("a", T0 + timedelta(hours=1)) is True
    assert repo.revoke_api_token("a", T0 + timedelta(hours=2)) is False
    assert repo.revoke_api_token(b, T0) is True
    assert repo.revoke_api_token("missing", T0) is False
    row = repo.get_api_token(a)
    assert row is not None and row.revoked_at == T0 + timedelta(hours=1)


def test_touch_records_last_use(session: Session) -> None:
    repo = Repository(session)
    token_id = make(repo)
    repo.touch_api_token(token_id, T0 + timedelta(minutes=5))
    session.expire_all()
    row = repo.get_api_token(token_id)
    assert row is not None and row.last_used_at == T0 + timedelta(minutes=5)
