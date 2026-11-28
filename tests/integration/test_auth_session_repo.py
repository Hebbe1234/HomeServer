from datetime import timedelta

from sqlalchemy.orm import Session

from homeserver.store.repo import Repository
from tests.helpers import T0


def make(repo: Repository, key: str = "h1") -> None:
    repo.create_auth_session(
        session_hash=key,
        subject="42",
        email="o@example.com",
        now=T0,
        expires_at=T0 + timedelta(days=14),
    )


def test_create_get_touch(session: Session) -> None:
    repo = Repository(session)
    make(repo)
    row = repo.get_auth_session("h1")
    assert row is not None and (row.subject, row.email, row.revoked_at) == (
        "42",
        "o@example.com",
        None,
    )
    assert "h1" not in repr(row)
    repo.touch_auth_session("h1", T0 + timedelta(hours=1))
    session.expire_all()
    touched = repo.get_auth_session("h1")
    assert touched is not None and touched.last_seen_at == T0 + timedelta(hours=1)
    assert repo.get_auth_session("missing") is None


def test_revoke_one_and_all(session: Session) -> None:
    repo = Repository(session)
    make(repo, "a")
    make(repo, "b")
    make(repo, "c")
    repo.revoke_auth_session("a", T0)
    assert repo.revoke_all_auth_sessions(T0 + timedelta(hours=1)) == 2
    session.expire_all()
    first = repo.get_auth_session("a")
    assert first is not None and first.revoked_at == T0  # not overwritten by revoke-all
    last = repo.get_auth_session("c")
    assert last is not None and last.revoked_at == T0 + timedelta(hours=1)
