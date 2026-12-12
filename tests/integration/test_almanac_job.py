from contextlib import contextmanager
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.orm import Session

from homeserver.almanac import Entry
from homeserver.almanac_job import make_almanac_job, stale_entries
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2027, 12, 20, 6, 0, tzinfo=UTC)


def entry(ident: str, verified: date, month: int = 12, day: int = 31) -> Entry:
    return Entry(
        ident,
        f"Title {ident}",
        f"https://x.dk/{ident}",
        verified,
        {"month": month, "day": day},
        {},
        False,
    )


def _open_repo(session: Session) -> Any:
    repo = Repository(session)

    @contextmanager
    def open_repo() -> Any:
        yield repo

    return open_repo


class FakeTodoist:
    def __init__(self, fail: bool = False) -> None:
        self.created: list[tuple[str, str | None]] = []
        self.fail = fail

    async def __call__(self, content: str, description: str | None) -> str:
        if self.fail:
            raise RuntimeError("todoist down")
        self.created.append((content, description))
        return f"task-{len(self.created)}"


def test_stale_means_verified_more_than_12_months_ago() -> None:
    old = entry("old", date(2026, 12, 19))
    edge = entry("edge", date(2026, 12, 20))  # exactly 12 months: not yet stale
    fresh = entry("fresh", date(2027, 6, 1))
    assert [e.id for e in stale_entries([old, edge, fresh], date(2027, 12, 20))] == ["old"]


async def test_creates_one_task_per_stale_entry_and_is_idempotent(session: Session) -> None:
    entries = [entry("old", date(2026, 1, 5)), entry("fresh", date(2027, 11, 1))]
    todoist = FakeTodoist()
    job = make_almanac_job(_open_repo(session), FixedClock(NOW), lambda: entries, todoist)

    await job()
    await job()

    assert todoist.created == [
        ("Verify almanac entry: Title old", "https://x.dk/old (last verified 2026-01-05)")
    ]


async def test_a_new_verification_date_allows_a_new_task_next_year(session: Session) -> None:
    todoist = FakeTodoist()
    clock = FixedClock(NOW)
    job_old = make_almanac_job(
        _open_repo(session), clock, lambda: [entry("a", date(2026, 1, 5))], todoist
    )
    await job_old()
    # The owner verified it on 2027-12-21; a year later it is stale again.
    clock.advance(__import__("datetime").timedelta(days=370))
    job_new = make_almanac_job(
        _open_repo(session), clock, lambda: [entry("a", date(2027, 12, 21))], todoist
    )
    await job_new()
    assert len(todoist.created) == 2


async def test_a_failing_todoist_creates_no_record_so_the_next_run_retries(
    session: Session,
) -> None:
    entries = [entry("old", date(2026, 1, 5))]
    broken = FakeTodoist(fail=True)
    await make_almanac_job(_open_repo(session), FixedClock(NOW), lambda: entries, broken)()
    ok = FakeTodoist()
    await make_almanac_job(_open_repo(session), FixedClock(NOW), lambda: entries, ok)()
    assert len(ok.created) == 1


async def test_without_a_todoist_client_the_job_still_records_status(session: Session) -> None:
    repo = Repository(session)
    entries = [entry("old", date(2026, 1, 5))]
    await make_almanac_job(_open_repo(session), FixedClock(NOW), lambda: entries, None)()
    rows = repo.list_almanac_status()
    assert [(r.entry_key, r.next_date, r.verified_on, r.task_for) for r in rows] == [
        ("old", date(2027, 12, 31), date(2026, 1, 5), None)
    ]
