from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import httpx
import respx
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.orm import Session

from homeserver.backlog import BacklogIssue
from homeserver.backlog_job import last_sync, make_backlog_job, upsert_backlog
from homeserver.core.config import Settings
from homeserver.store.models import BacklogIndexRow
from homeserver.store.repo import Repository
from tests.integration.conftest import REPO_ROOT


def _t(day: int) -> datetime:
    return datetime(2026, 12, day, 9, tzinfo=UTC)


def _issue(number: int, labels: tuple[str, ...], **kw: object) -> BacklogIssue:
    base: dict[str, object] = {
        "number": number,
        "title": f"Issue {number}",
        "body": f"Gist of {number}.",
        "labels": labels,
        "state": "open",
        "state_reason": None,
        "closed_at": None,
        "updated_at": _t(1),
    }
    return BacklogIssue(**{**base, **kw})  # type: ignore[arg-type]


FIXTURE = [
    _issue(9101, ("idea",)),
    _issue(9102, ("idea",), state="closed", state_reason="not_planned", closed_at=_t(2)),
    _issue(9103, ("epic",)),
    _issue(
        9104, (), state="closed", state_reason="completed", closed_at=_t(2), body="Part of #9103"
    ),
    _issue(9105, (), body="Part of #9103\n\nOpen task"),
    _issue(9106, ("idea",), state="closed", state_reason="completed", closed_at=_t(3)),
]


def _rows(session: Session) -> dict[int, BacklogIndexRow]:
    session.expire_all()
    rows = session.scalars(
        select(BacklogIndexRow).where(BacklogIndexRow.number.between(9100, 9199))
    ).all()
    return {r.number: r for r in rows}


def test_upsert_maps_rules_is_idempotent_and_flips_closed(session: Session) -> None:
    repo = Repository(session)
    assert upsert_backlog(repo, FIXTURE) == 6
    session.flush()
    by = _rows(session)
    assert {n: (r.kind, r.state) for n, r in by.items()} == {
        9101: ("idea", "open"),
        9102: ("idea", "rejected"),
        9103: ("epic", "open"),
        9104: ("task", "built"),
        9105: ("task", "open"),
        9106: ("idea", "built"),
    }
    assert by[9105].gist == "Open task" and by[9105].parent == 9103
    snapshot = {n: (r.kind, r.state, r.gist, r.updated_at) for n, r in by.items()}

    upsert_backlog(repo, FIXTURE)
    session.flush()
    again = _rows(session)
    assert len(again) == 6
    assert {n: (r.kind, r.state, r.gist, r.updated_at) for n, r in again.items()} == snapshot

    upsert_backlog(
        repo,
        [
            _issue(
                9105,
                (),
                state="closed",
                state_reason="completed",
                closed_at=_t(5),
                updated_at=_t(5),
            )
        ],
    )
    session.flush()
    flipped = _rows(session)[9105]
    assert flipped.state == "built" and flipped.closed_at == _t(5)
    assert last_sync(repo) is not None and last_sync(repo) >= _t(5)  # type: ignore[operator]


def test_tsvector_is_searchable(session: Session) -> None:
    repo = Repository(session)
    upsert_backlog(repo, [_issue(9107, ("idea",), title="Rain radar", body="Shows showers")])
    session.flush()
    hit = session.scalar(
        text(
            "SELECT number FROM backlog_index WHERE tsv @@ plainto_tsquery('danish', 'radar')"
            " AND number = 9107"
        )
    )
    assert hit == 9107


def test_migration_creates_and_drops_backlog_index(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    assert inspect(engine).get_pk_constraint("backlog_index")["constrained_columns"] == ["number"]
    try:
        command.downgrade(config, "0062")
        assert "backlog_index" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "backlog_index" in inspect(engine).get_table_names()


def _settings() -> Settings:
    return Settings(
        database_url="postgresql://u@h/db",
        home_lat=55.7,
        home_lon=12.5,
        github_token=SecretStr("ghp_topsecret"),
        github_repo="o/r",
    )


def _open(repo: Repository):  # type: ignore[no-untyped-def]
    @contextmanager
    def open_repo() -> Iterator[Repository]:
        yield repo

    return open_repo


@respx.mock
async def test_job_stores_rows_and_uses_cursor(session: Session) -> None:
    repo = Repository(session)
    upsert_backlog(repo, [_issue(9108, (), updated_at=_t(10))])
    session.flush()
    route = respx.get("https://api.github.com/repos/o/r/issues").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "number": 9109,
                    "title": "New idea",
                    "body": "Fresh.",
                    "state": "open",
                    "labels": [{"name": "idea"}],
                    "updated_at": "2026-12-20T08:00:00Z",
                }
            ],
        )
    )
    await make_backlog_job(_settings(), _open(repo))()
    assert "2026-12-10" in route.calls[0].request.url.params["since"] or (
        route.calls[0].request.url.params["since"] >= "2026-12-10"
    )
    row = _rows(session)[9109]
    assert row.kind == "idea" and row.gist == "Fresh."


@respx.mock
async def test_job_leaves_table_untouched_and_warns_on_github_error(
    session: Session, caplog: object
) -> None:
    repo = Repository(session)
    upsert_backlog(repo, [_issue(9110, ("idea",))])
    session.flush()
    respx.get("https://api.github.com/repos/o/r/issues").mock(return_value=httpx.Response(500))
    caplog.set_level("WARNING")  # type: ignore[attr-defined]
    await make_backlog_job(_settings(), _open(repo))()
    by = _rows(session)
    assert set(by) == {9110} and by[9110].state == "open"
    text_ = str(getattr(caplog, "text", ""))
    assert "backlog sync skipped" in text_ and "ghp_topsecret" not in text_
