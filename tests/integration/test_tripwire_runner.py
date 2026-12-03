import asyncio
from datetime import timedelta

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.core.scheduler import _run_job
from homeserver.sources.base import Record
from homeserver.store.db import make_open_repo
from homeserver.store.repo import Repository
from homeserver.tripwires import create_tripwire, evaluate_tripwires, make_tripwire_hook
from tests.helpers import T0, FixedClock

PRED = {"source": "fuel", "field": "petrol_dkk_per_liter", "comparator": "<", "threshold": 13.5}
SETTINGS = Settings(database_url="postgresql://x/test_x", home_lat=55.68, home_lon=12.57)


def put_price(repo: Repository, clock: FixedClock, price: float) -> None:
    repo.upsert_record(
        Record("fuel", "petrol_price", "a", {"label": "x", "dkk_per_liter": price}, clock.now())
    )


def run(repo: Repository, clock: FixedClock, source: str = "fuel") -> list[int]:
    return evaluate_tripwires(repo, SETTINGS, clock, source)


def test_fires_once_then_not_on_later_runs(session: Session) -> None:
    repo, clock = Repository(session), FixedClock()
    t = create_tripwire(repo, "cheap", PRED, False, T0)
    put_price(repo, clock, 14.0)
    assert run(repo, clock) == []
    clock.advance(timedelta(minutes=30))
    put_price(repo, clock, 13.0)
    assert run(repo, clock) == [t.id]
    clock.advance(timedelta(minutes=30))
    assert run(repo, clock) == []
    (done,) = repo.list_tripwires("fired")
    assert done.fired_value == 13.0 and done.fired_at == T0 + timedelta(minutes=30)


def test_other_source_is_ignored(session: Session) -> None:
    repo, clock = Repository(session), FixedClock()
    create_tripwire(repo, "cheap", PRED, False, T0)
    put_price(repo, clock, 13.0)
    assert run(repo, clock, "library") == []
    assert repo.list_tripwires("fired") == []


def test_rearm_after_24_hours_only(session: Session) -> None:
    repo, clock = Repository(session), FixedClock()
    t = create_tripwire(repo, "cheap", PRED, True, T0)
    put_price(repo, clock, 13.0)
    assert run(repo, clock) == [t.id]
    clock.advance(timedelta(hours=23, minutes=59))
    assert run(repo, clock) == []
    clock.advance(timedelta(minutes=1))
    put_price(repo, clock, 12.0)
    assert run(repo, clock) == [t.id]
    assert repo.list_tripwires("fired")[0].fired_value == 12.0


def test_for_hours_window_over_runs(session: Session) -> None:
    repo, clock = Repository(session), FixedClock()
    t = create_tripwire(repo, "steady", PRED | {"for_hours": 2}, False, T0)
    fired: list[int] = []
    for price in (13.0, 13.0, 13.0, 13.0, 13.0):  # a run every 30 min
        put_price(repo, clock, price)
        fired += run(repo, clock)
        clock.advance(timedelta(minutes=30))
    assert fired == [t.id]
    assert repo.list_tripwires("fired")[0].fired_at == T0 + timedelta(hours=2)


def test_for_hours_restarts_after_a_break(session: Session) -> None:
    repo, clock = Repository(session), FixedClock()
    t = create_tripwire(repo, "steady", PRED | {"for_hours": 2}, False, T0)
    fired: dict[int, list[int]] = {}
    for hour, price in enumerate((13.0, 13.0, 14.0, 13.0, 13.0, 13.0, 13.0)):  # a run per hour
        put_price(repo, clock, price)
        fired[hour] = run(repo, clock)
        clock.advance(timedelta(hours=1))
    # below again from hour 3, so two full hours are only held at hour 5
    assert {h for h, ids in fired.items() if ids} == {5}
    assert repo.list_tripwires("fired")[0].id == t.id


class FuelSource:
    name = "fuel"
    interval_minutes = 30
    max_age_minutes = 90

    def __init__(self, clock: FixedClock, price: float | None) -> None:
        self.clock, self.price = clock, price

    async def fetch(self) -> list[Record]:
        if self.price is None:
            raise RuntimeError("feed down")
        payload = {"label": "x", "dkk_per_liter": self.price}
        return [Record("fuel", "petrol_price", "a", payload, self.clock.now())]


def test_hook_in_the_runner_fires_after_success_and_never_after_failure(engine: Engine) -> None:
    open_repo = make_open_repo(engine)
    clock = FixedClock()
    hook = make_tripwire_hook(SETTINGS, open_repo, clock)
    with open_repo() as repo:
        t = create_tripwire(repo, "cheap", PRED, False, T0)
        put_price(repo, clock, 13.0)  # already true in storage, but the run below fails
        repo.session.commit()

    def fired_ids() -> list[int]:
        with open_repo() as repo:
            return [x.id for x in repo.list_tripwires("fired")]

    try:
        asyncio.run(_run_job(FuelSource(clock, None), open_repo, clock, hook))
        assert fired_ids() == []
        asyncio.run(_run_job(FuelSource(clock, 13.0), open_repo, clock, hook))
        asyncio.run(_run_job(FuelSource(clock, 12.9), open_repo, clock, hook))
        assert fired_ids() == [t.id]
    finally:
        with open_repo() as repo:
            for table in ("tripwire", "tripwire_sample", "records", "source_status", "source_run"):
                repo.session.execute(text(f"DELETE FROM {table}"))  # noqa: S608
            repo.session.commit()
