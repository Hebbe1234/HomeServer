from contextlib import contextmanager
from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from homeserver import token_cli
from homeserver.core import tokens
from homeserver.store.repo import Repository
from tests.helpers import T0, FixedClock


@pytest.fixture
def open_repo(session: Session):  # type: ignore[no-untyped-def]
    @contextmanager
    def opener():  # type: ignore[no-untyped-def]
        yield Repository(session)

    return opener


def test_create_list_revoke_flow(
    open_repo,
    capsys: pytest.CaptureFixture[str],  # type: ignore[no-untyped-def]
) -> None:
    clock = FixedClock()
    assert token_cli.main(["create", "laptop", "--scope", "write:additive"], open_repo, clock) == 0
    out = capsys.readouterr().out
    secret_token = out.strip().splitlines()[-1]
    parsed = tokens.parse(secret_token)
    assert parsed is not None
    with open_repo() as repo:
        row = repo.get_api_token(parsed[0])
    assert row is not None and row.scope == "write:additive"
    assert row.expires_at == T0 + timedelta(days=90)
    assert parsed[1] not in row.secret_hash  # only the hash is stored

    assert token_cli.main(["list"], open_repo, clock) == 0
    listed = capsys.readouterr().out
    assert "laptop" in listed and "active" in listed and parsed[1] not in listed

    assert token_cli.main(["revoke", "laptop"], open_repo, clock) == 0
    assert token_cli.main(["revoke", "laptop"], open_repo, clock) == 1
    token_cli.main(["list"], open_repo, clock)
    assert "revoked" in capsys.readouterr().out


def test_bad_input_is_a_readable_error(
    open_repo,
    capsys: pytest.CaptureFixture[str],  # type: ignore[no-untyped-def]
) -> None:
    clock = FixedClock()
    assert token_cli.main(["create", "x", "--days", "999"], open_repo, clock) == 1
    assert "365" in capsys.readouterr().err
    assert token_cli.main(["create", "dup"], open_repo, clock) == 0
    capsys.readouterr()
    assert token_cli.main(["create", "dup"], open_repo, clock) == 1
    assert "already exists" in capsys.readouterr().err


def test_create_feed_token(
    open_repo,
    capsys: pytest.CaptureFixture[str],  # type: ignore[no-untyped-def]
) -> None:
    assert (
        token_cli.main(["create", "phone-cal", "--scope", "feed:read"], open_repo, FixedClock())
        == 0
    )
    out = capsys.readouterr()
    parsed = tokens.parse(out.out.strip().splitlines()[-1])
    assert parsed is not None
    with open_repo() as repo:
        row = repo.get_api_token(parsed[0])
    assert row is not None and row.scope == "feed:read"
    assert "calendar" not in out.err and "warning" not in out.err
