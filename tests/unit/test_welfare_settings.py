from homeserver.core.config import Settings
from homeserver.core.scheduler import build_scheduler
from homeserver.sources.base import SourceRegistry


def test_defaults_are_safe() -> None:
    s = Settings(database_url="postgresql://u@h/db", home_lat=55.7, home_lon=12.5)
    assert (s.welfare_dry_run, s.welfare_notify_cmd, s.welfare_check_minutes) == (True, "", 15)


def test_every_job_is_scheduled() -> None:
    async def job() -> None:
        pass

    class C:
        def now(self):  # type: ignore[no-untyped-def]
            from datetime import UTC, datetime

            return datetime.now(UTC)

    sched = build_scheduler(SourceRegistry(), lambda: None, C(), every=[("welfare", job, 15)])  # type: ignore[arg-type]
    assert sched.get_job("welfare") is not None
