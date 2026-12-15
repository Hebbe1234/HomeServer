from datetime import UTC, datetime

import httpx
import respx
from pydantic import SecretStr

from homeserver.core.config import Settings
from homeserver.unblock import UnblockItem
from homeserver.unblock_job import make_unblock_job, weekly_sample
from tests.helpers import FixedClock

ISSUES = "https://api.github.com/repos/o/r/issues"
SUNDAY = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
MONDAY = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


def test_weekly_sample_has_numbers_only() -> None:
    items = [
        UnblockItem(11, "Secret title", 9, 10, "task", ("A",)),
        UnblockItem(12, "Other title", 2, 5, "decision", ()),
    ]
    sample = weekly_sample(items, closed=3)
    assert sample == {"count": 2, "minutes": 15, "oldest_days": 9, "closed": 3}
    assert "title" not in str(sample).lower()


def test_weekly_sample_of_nothing() -> None:
    assert weekly_sample([], 0) == {"count": 0, "minutes": 0, "oldest_days": 0, "closed": 0}


def _settings() -> Settings:
    return Settings(
        database_url="postgresql://x/y",
        home_lat=55.68,
        home_lon=12.57,
        github_token=SecretStr("t"),
        github_repo="o/r",
    )


@respx.mock
async def test_job_does_nothing_on_other_days() -> None:
    route = respx.get(ISSUES).mock(return_value=httpx.Response(200, json=[]))
    await make_unblock_job(
        _settings(), lambda: (_ for _ in ()).throw(AssertionError), FixedClock(MONDAY)
    )()
    assert route.call_count == 0


@respx.mock
async def test_job_skips_quietly_when_github_fails() -> None:
    respx.get(ISSUES).mock(return_value=httpx.Response(500))

    def no_repo() -> None:
        raise AssertionError("must not write")

    await make_unblock_job(_settings(), no_repo, FixedClock(SUNDAY))()  # type: ignore[arg-type]
