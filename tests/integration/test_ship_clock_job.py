from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import httpx
import respx
from pydantic import SecretStr
from sqlalchemy import Engine, inspect, select
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.ship_clock import ClosedIssue, MergedPr, ShipFacts, compute_sample
from homeserver.ship_clock_job import make_ship_clock_job
from homeserver.store.models import ShipRunRow, ShipSampleRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 9, 4, 0, tzinfo=UTC)
BASE = "https://api.github.com/repos/o/r"


def _settings() -> Settings:
    return Settings(
        database_url="postgresql://u@h/db",
        home_lat=55.7,
        home_lon=12.5,
        github_token=SecretStr("ghp_topsecret"),
        github_repo="o/r",
    )


def _issue(n: int, labels: list[str], created: str, closed: str | None = None, **kw: Any) -> Any:
    return {
        "number": n,
        "title": "secret title",
        "body": kw.pop("body", ""),
        "state": "closed" if closed else "open",
        "created_at": created,
        "closed_at": closed,
        "labels": [{"name": x} for x in labels],
        **kw,
    }


def test_compute_sample_counts_medians_and_queue() -> None:
    t = datetime
    facts = ShipFacts(
        closed=[
            ClosedIssue(1, t(2026, 12, 8, 10, tzinfo=UTC), t(2026, 12, 9, 1, tzinfo=UTC), False),
            ClosedIssue(2, t(2026, 12, 8, 12, tzinfo=UTC), t(2026, 12, 9, 2, tzinfo=UTC), True),
            ClosedIssue(3, t(2026, 12, 1, 0, tzinfo=UTC), t(2026, 12, 2, 0, tzinfo=UTC), False),
        ],
        merged=[
            MergedPr(frozenset({1}), t(2026, 12, 8, 14, tzinfo=UTC), t(2026, 12, 9, 0, tzinfo=UTC)),
            MergedPr(frozenset({3}), t(2026, 12, 1, 6, tzinfo=UTC), t(2026, 12, 2, 0, tzinfo=UTC)),
        ],
        queue_length=7,
        stalled_human=2,
        idea_children=[3, 5],
    )
    s = compute_sample(facts, NOW)
    assert (s.closed_agent, s.closed_human) == (1, 1)
    assert s.median_merge_hours == 19.0  # 14h and 24h
    assert s.median_start_hours == 5.0  # 4h and 6h
    assert (s.queue_length, s.stalled_human, s.avg_children) == (7, 2, 4.0)


def test_compute_sample_empty_has_no_medians() -> None:
    s = compute_sample(ShipFacts([], [], 0, 0), NOW)
    assert s.median_merge_hours is None and s.avg_children is None and s.closed_agent == 0


def _mock_github() -> None:
    def issues(request: httpx.Request) -> httpx.Response:
        q = request.url.params
        if q.get("page", "1") != "1":
            return httpx.Response(200, json=[])
        if q.get("labels") == "auto-breakdown":
            return httpx.Response(
                200,
                json=[
                    _issue(
                        50,
                        ["idea", "auto-breakdown"],
                        "2026-11-01T00:00:00Z",
                        body="- [ ] #1\n- [ ] #2",
                    ),
                    _issue(51, ["idea", "auto-breakdown"], "2026-11-01T00:00:00Z", body="none"),
                ],
            )
        if q.get("state") == "closed":
            return httpx.Response(
                200,
                json=[
                    _issue(1, [], "2026-12-08T10:00:00Z", "2026-12-09T01:00:00Z"),
                    _issue(2, ["needs-human"], "2026-12-08T10:00:00Z", "2026-12-09T02:00:00Z"),
                    _issue(3, ["idea"], "2026-12-01T10:00:00Z", "2026-12-09T02:00:00Z"),
                    {
                        **_issue(4, [], "2026-12-01T10:00:00Z", "2026-12-09T02:00:00Z"),
                        "pull_request": {},
                    },
                ],
            )
        return httpx.Response(
            200,
            json=[
                _issue(10, [], "2026-12-08T00:00:00Z"),
                _issue(11, ["needs-human"], "2026-12-08T00:00:00Z"),
                _issue(12, ["epic"], "2026-12-08T00:00:00Z"),
            ],
        )

    respx.get(f"{BASE}/issues").mock(side_effect=issues)
    respx.get(f"{BASE}/pulls").mock(
        side_effect=lambda r: httpx.Response(
            200,
            json=[
                {
                    "number": 100,
                    "title": "x",
                    "body": "Closes #1",
                    "head": {"ref": "feat/issue-1"},
                    "created_at": "2026-12-08T12:00:00Z",
                    "merged_at": "2026-12-09T00:30:00Z",
                    "updated_at": "2026-12-09T00:30:00Z",
                }
            ]
            if r.url.params.get("page", "1") == "1"
            else [],
        )
    )


def _open_repo(session: Session) -> Any:
    repo = Repository(session)

    @contextmanager
    def open_repo() -> Any:
        yield repo

    return open_repo


@respx.mock
async def test_job_is_idempotent_per_day(session: Session) -> None:
    _mock_github()
    job = make_ship_clock_job(_settings(), _open_repo(session), FixedClock(NOW))
    await job()
    await job()
    rows = session.scalars(select(ShipSampleRow)).all()
    assert len(rows) == 1
    row = rows[0]
    assert (row.closed_agent, row.closed_human) == (1, 1)
    assert (row.queue_length, row.stalled_human) == (1, 1)
    assert row.median_merge_hours == 14.5 and row.median_start_hours == 2.0
    assert row.avg_children == 2.0
    runs = session.scalars(select(ShipRunRow)).all()
    assert len(runs) == 2 and all(r.ok for r in runs)


@respx.mock
async def test_job_failure_keeps_samples_and_records_failed_run(
    session: Session, caplog: Any
) -> None:
    _mock_github()
    await make_ship_clock_job(_settings(), _open_repo(session), FixedClock(NOW))()
    respx.reset()
    respx.get(f"{BASE}/issues").mock(return_value=httpx.Response(500, text="ghp_topsecret"))
    await make_ship_clock_job(_settings(), _open_repo(session), FixedClock(NOW))()
    assert len(session.scalars(select(ShipSampleRow)).all()) == 1
    runs = session.scalars(select(ShipRunRow).order_by(ShipRunRow.id)).all()
    assert [r.ok for r in runs] == [True, False]
    assert runs[1].error == "github request failed: HTTP 500"
    assert "ghp_topsecret" not in caplog.text


def test_migration_creates_ship_tables(engine: Engine) -> None:
    names = inspect(engine).get_table_names()
    assert "ship_sample" in names and "ship_run" in names
