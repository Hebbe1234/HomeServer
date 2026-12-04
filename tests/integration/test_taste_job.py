from datetime import UTC, datetime

import httpx
import respx
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import Engine, inspect, select
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.store.models import TasteDecisionRow
from homeserver.store.repo import Repository
from homeserver.taste import TasteIssue
from homeserver.taste_job import make_taste_job, upsert_taste
from tests.helpers import FixedClock
from tests.integration.conftest import REPO_ROOT

NOW = datetime(2026, 12, 4, 2, 30, tzinfo=UTC)
CREATED = datetime(2026, 11, 20, 8, tzinfo=UTC)


def _issue(number: int, title: str = "Rain radar", **kw: object) -> TasteIssue:
    base: dict[str, object] = {
        "number": number,
        "title": title,
        "body": "",
        "state": "open",
        "state_reason": None,
        "labels": ["idea", "agent-generated"],
        "created_at": CREATED,
        "closed_at": None,
        "owner_quote": None,
    }
    return TasteIssue(**{**base, **kw})  # type: ignore[arg-type]


def test_upsert_twice_does_not_duplicate_and_keeps_struck(session: Session) -> None:
    repo = Repository(session)
    clock = FixedClock(NOW)
    upsert_taste(
        repo, [_issue(9001), _issue(9002, state="closed", state_reason="not_planned")], clock
    )
    session.flush()
    row = session.get(TasteDecisionRow, 9001)
    assert row is not None and row.struck is False and row.outcome == "waiting"
    assert row.themes == ["weather"] and row.days_waited == 13
    row.struck = True
    session.flush()

    upsert_taste(repo, [_issue(9001, title="Rain radar v2", labels=["idea"]), _issue(9002)], clock)
    session.flush()
    session.expire_all()
    rows = session.scalars(
        select(TasteDecisionRow).where(TasteDecisionRow.issue_number.in_([9001, 9002]))
    ).all()
    assert len(rows) == 2
    by = {r.issue_number: r for r in rows}
    assert by[9001].struck is True
    assert by[9001].title == "Rain radar v2" and by[9001].outcome == "approved"
    assert by[9002].outcome == "waiting" and by[9002].decided_at is None


def test_migration_creates_and_drops_taste_decision(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    assert inspect(engine).get_pk_constraint("taste_decision")["constrained_columns"] == [
        "issue_number"
    ]
    try:
        command.downgrade(config, "0032")
        assert "taste_decision" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "taste_decision" in inspect(engine).get_table_names()


@respx.mock
async def test_job_keeps_old_rows_when_github_fails(
    engine: Engine, session: Session, caplog: object
) -> None:
    repo = Repository(session)
    upsert_taste(repo, [_issue(9003)], FixedClock(NOW))
    session.flush()
    respx.get("https://api.github.com/repos/o/r/issues").mock(return_value=httpx.Response(500))
    settings = Settings(
        database_url="postgresql://u@h/db",
        home_lat=55.7,
        home_lon=12.5,
        github_token=SecretStr("ghp_topsecret"),
        github_repo="o/r",
    )
    from contextlib import contextmanager

    @contextmanager
    def open_repo():  # type: ignore[no-untyped-def]
        yield repo

    await make_taste_job(settings, open_repo, FixedClock(NOW))()
    session.expire_all()
    assert session.get(TasteDecisionRow, 9003) is not None
    assert "ghp_topsecret" not in str(getattr(caplog, "text", ""))
