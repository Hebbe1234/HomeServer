from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from homeserver.gaps import Run, coverage, expected_per_day

TZ = ZoneInfo("Europe/Copenhagen")
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)  # 13:00 local


def hourly(start: datetime, end: datetime, skip: set[int] | None = None) -> list[Run]:
    runs, t, i = [], start, 0
    while t < end:
        if i not in (skip or set()):
            runs.append(Run(t, True))
        t += timedelta(hours=1)
        i += 1
    return runs


def by_day(result):
    return {str(d.day): d for d in result}


def test_expected_per_day() -> None:
    assert expected_per_day(60) == 24
    assert expected_per_day(15) == 96


def test_outage_partial_complete_and_unknown() -> None:
    runs = hourly(datetime(2026, 12, 5, 0, 0, tzinfo=UTC), datetime(2026, 12, 5, 23, 0, tzinfo=UTC))
    # Dec 6 outage (no runs), Dec 7 half the hours, Dec 8-9 full, Dec 10 so far.
    runs += hourly(
        datetime(2026, 12, 7, 0, 0, tzinfo=UTC), datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    )
    runs += hourly(datetime(2026, 12, 8, 0, 0, tzinfo=UTC), NOW)
    res = coverage(runs, 24, 8, TZ, NOW)
    states = {d.day.day: d.state for d in res}
    assert states[3] == "unknown" and states[4] == "unknown"
    assert states[5] == "complete"  # 23 of 24 local hours inside the UTC day is enough
    assert states[6] == "missing"
    assert states[7] == "partial"
    assert states[8] == "complete" and states[9] == "complete"
    assert states[10] == "complete"  # today only judged on the hours that have passed


def test_failed_runs_do_not_count() -> None:
    runs = [Run(datetime(2026, 12, 9, 10, 0, tzinfo=UTC), True), Run(NOW, False)]
    res = coverage(runs, 24, 2, TZ, NOW)
    assert res[1].state == "missing" and res[1].ok_runs == 0


def test_not_replayable_gaps_are_permanent_but_unknown_stays() -> None:
    runs = hourly(datetime(2026, 12, 7, 0, 0, tzinfo=UTC), datetime(2026, 12, 8, 0, 0, tzinfo=UTC))
    runs += [Run(datetime(2026, 12, 9, 10, 0, tzinfo=UTC), True)]
    res = coverage(runs, 24, 5, TZ, NOW, replayable=False)
    states = {d.day.day: d.state for d in res}
    assert states[6] == "unknown"
    assert states[7] == "complete"
    assert states[8] == "permanent"
    assert states[9] == "permanent"  # partial and not replayable


def test_no_runs_is_all_unknown() -> None:
    assert {d.state for d in coverage([], 24, 3, TZ, NOW)} == {"unknown"}


def test_dst_day_is_judged_on_its_real_length() -> None:
    # 2026-03-29 has 23 local hours in Copenhagen; hourly runs on all of them are complete.
    day_start = datetime(2026, 3, 28, 23, 0, tzinfo=UTC)
    runs = hourly(day_start, day_start + timedelta(hours=23)) + hourly(
        datetime(2026, 3, 28, 0, 0, tzinfo=UTC), day_start
    )
    now = datetime(2026, 3, 30, 12, 0, tzinfo=UTC)
    res = coverage(runs, 24, 2, TZ, now, dense=True)
    dst = next(d for d in res if d.day.day == 29)
    assert dst.state == "complete" and dst.ok_runs == 23 and dst.expected_runs == 23
    assert dst.hours is not None and len(dst.hours) == 23
    assert set(dst.hours) == {"complete"}


def test_dense_hours_grid() -> None:
    runs = hourly(datetime(2026, 12, 9, 0, 0, tzinfo=UTC), NOW, skip={30})
    res = coverage(runs, 24, 1, TZ, NOW, dense=True)
    hours = res[0].hours
    assert hours is not None and len(hours) == 24
    assert hours[:13].count("missing") == 1  # local hours 0-12 passed; one was skipped
    assert hours[13:] == ["unknown"] * 11  # the future


def test_backfill_run_makes_a_missing_day_complete() -> None:
    day_start = datetime(2026, 12, 8, 23, 0, tzinfo=UTC)  # local midnight of Dec 9
    runs = [Run(datetime(2026, 12, 7, 10, 0, tzinfo=UTC), True)]
    assert coverage(runs, 24, 2, TZ, NOW)[0].state == "missing"
    runs.append(Run(day_start, True, backfill=True))
    healed = coverage(runs, 24, 2, TZ, NOW, dense=True)[0]
    assert healed.state == "complete"
    assert healed.hours is not None and set(healed.hours) == {"complete"}


def test_incomplete_days_and_note() -> None:
    from datetime import date
    from types import SimpleNamespace

    from homeserver.core.config import Settings
    from homeserver.gaps import incomplete_days, incomplete_note
    from tests.helpers import FixedClock

    runs = hourly(datetime(2026, 12, 1, 0, 0, tzinfo=UTC), NOW, skip=set(range(48, 72)))
    repo = SimpleNamespace(
        list_runs=lambda source, since: [SimpleNamespace(**vars(r)) for r in runs]
    )
    settings = Settings(
        database_url="postgresql://x", home_lat=1.0, home_lon=2.0, todoist_interval_minutes=60
    )
    bad = incomplete_days(
        repo, settings, FixedClock(NOW), "todoist", date(2026, 12, 1), date(2026, 12, 9)
    )  # type: ignore[arg-type]
    assert bad == {date(2026, 12, 3)}
    assert (
        incomplete_days(
            repo, settings, FixedClock(NOW), "nosuch", date(2026, 12, 1), date(2026, 12, 9)
        )
        == set()
    )  # type: ignore[arg-type]
    assert incomplete_note("garmin", 0) is None
    assert incomplete_note("garmin", 1) == "1 day of garmin data is incomplete and left out"
    assert incomplete_note("garmin", 3) == "3 days of garmin data are incomplete and left out"
