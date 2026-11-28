from datetime import timedelta
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from homeserver.store.repo import Repository
from tests.helpers import T0


def test_add_and_prune_auth_events(session: Session) -> None:
    repo = Repository(session)
    repo.add_auth_event(
        at=T0,
        event="denied",
        client="203.0.113.9",
        path="/today",
        reason="missing credentials",
        status=401,
        proxied=False,
    )
    repo.add_auth_event(
        at=T0 + timedelta(days=100),
        event="login_failed",
        client="203.0.113.9",
        path=None,
        reason="bad state" * 40,  # longer than the column: must be cut, not fail
        status=None,
        proxied=True,
    )
    session.flush()
    assert repo.prune_auth_events(T0 + timedelta(days=1)) == 1
    rows = session.execute(text("SELECT event, proxied FROM auth_event")).all()
    assert rows == [("login_failed", True)]


def test_grafana_auth_views_expose_metadata_only(session: Session) -> None:
    repo = Repository(session)
    repo.create_auth_session(
        session_hash="abc", subject="42", email="o@example.com", now=T0, expires_at=T0
    )
    session.execute(text(Path("deploy/grafana-view.sql").read_text()))
    secret = {"secret_hash", "subject", "email"}

    def columns(view: str) -> set[str]:
        sql = "SELECT column_name FROM information_schema.columns WHERE table_name = :v"
        return {r[0] for r in session.execute(text(sql), {"v": view})}

    for view in ("grafana_auth_events", "grafana_auth_tokens", "grafana_auth_sessions"):
        assert columns(view), view
        assert not columns(view) & secret, view
    assert "id" not in columns("grafana_auth_sessions")  # the hashed session id stays private
