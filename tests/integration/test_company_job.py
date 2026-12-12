from datetime import UTC, date, datetime, timedelta

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect, select
from sqlalchemy.orm import Session

from homeserver.api.company import build_company
from homeserver.company_job import store_company
from homeserver.core.config import Settings
from homeserver.sources.base import Record
from homeserver.store.models import CompanyDayRow, CompanyWeekRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.conftest import REPO_ROOT

OWNER = "aa:aa:aa:aa:aa:01"
GUEST = "bb:bb:bb:bb:bb:02"
KNOWN = "cc:cc:cc:cc:cc:03"
# Friday 2026-12-11 12:00 UTC (13:00 CET); the week starts Monday 2026-12-07
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
THURSDAY_EVENING = datetime(2026, 12, 10, 18, 0, tzinfo=UTC)  # 19:00 local


def _settings() -> Settings:
    return Settings(
        database_url="postgresql://u@h/db",
        home_lat=55.7,
        home_lon=12.5,
        presence_device_macs=OWNER,
    )


def _change(session: Session, mac: str, online: bool, at: datetime) -> None:
    Repository(session).upsert_record(
        Record(
            "network",
            "presence_change",
            f"{mac}@{at.isoformat()}",
            {"mac": mac, "online": online},
            at,
        )
    )


def _visit(session: Session, mac: str = GUEST, start: datetime = THURSDAY_EVENING) -> None:
    _change(session, OWNER, True, start - timedelta(hours=3))
    _change(session, mac, True, start)
    _change(session, mac, False, start + timedelta(hours=3))
    session.commit()


def _days(session: Session) -> list[CompanyDayRow]:
    return list(session.scalars(select(CompanyDayRow)))


def test_migration_creates_and_drops_tables(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    assert {c["name"] for c in inspect(engine).get_columns("company_week")} == {
        "week_start",
        "evenings_with_company",
        "shared_meals",
        "visit_hours",
        "guest_devices",
    }
    try:
        command.downgrade(config, "0053")
        assert "company_day" not in inspect(engine).get_table_names()
        assert "company_week" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "company_day" in inspect(engine).get_table_names()


def test_job_stores_visit_and_weekly_rollup_without_raw_macs(session: Session) -> None:
    _visit(session)
    repo = Repository(session)
    store_company(repo, _settings(), FixedClock(NOW))
    day = _days(session)
    assert [(d.day, d.evening_with_company, d.visit_minutes) for d in day] == [
        (date(2026, 12, 10), True, 180)
    ]
    assert GUEST not in str(day[0].guest_hashes) and len(day[0].guest_hashes) == 1
    week = session.get(CompanyWeekRow, date(2026, 12, 7))
    assert week is not None
    assert (week.evenings_with_company, week.visit_hours, week.guest_devices) == (1, 3.0, 1)


def test_job_is_idempotent(session: Session) -> None:
    _visit(session)
    repo = Repository(session)
    store_company(repo, _settings(), FixedClock(NOW))
    session.flush()
    first = [
        (r.week_start, r.evenings_with_company) for r in session.scalars(select(CompanyWeekRow))
    ]
    store_company(repo, _settings(), FixedClock(NOW))
    session.flush()
    again = [
        (r.week_start, r.evenings_with_company) for r in session.scalars(select(CompanyWeekRow))
    ]
    assert first == again
    assert len(_days(session)) == 1


def test_known_devices_are_not_visits(session: Session) -> None:
    _visit(session, KNOWN)
    Repository(session).set_device_label(KNOWN, None, True, NOW)
    store_company(Repository(session), _settings(), FixedClock(NOW))
    assert _days(session) == []


def test_visit_rows_older_than_90_days_are_pruned_but_weeks_stay(session: Session) -> None:
    _change(session, OWNER, True, NOW - timedelta(days=1))
    old = date(2026, 8, 1)
    session.add(
        CompanyDayRow(
            day=old, evening_with_company=True, shared_meals=0, visit_minutes=100, guest_hashes=[]
        )
    )
    session.add(
        CompanyWeekRow(
            week_start=date(2026, 7, 27),
            evenings_with_company=2,
            shared_meals=0,
            visit_hours=2.0,
            guest_devices=1,
        )
    )
    session.commit()
    store_company(Repository(session), _settings(), FixedClock(NOW))
    session.flush()
    assert session.get(CompanyDayRow, old) is None
    assert session.get(CompanyWeekRow, date(2026, 7, 27)) is not None


def test_without_network_history_nothing_is_stored_and_status_unknown(session: Session) -> None:
    repo = Repository(session)
    store_company(repo, _settings(), FixedClock(NOW))
    assert _days(session) == [] and list(session.scalars(select(CompanyWeekRow))) == []
    assert build_company(repo, _settings(), FixedClock(NOW)).status == "unknown"


def test_company_payload_has_current_week_median_and_empty_evenings(session: Session) -> None:
    _visit(session)
    for i, n in enumerate((1, 3, 5)):
        session.add(
            CompanyWeekRow(
                week_start=date(2026, 11, 30) - timedelta(weeks=i),
                evenings_with_company=n,
                shared_meals=0,
                visit_hours=1.0,
                guest_devices=1,
            )
        )
    session.commit()
    out = build_company(Repository(session), _settings(), FixedClock(NOW))
    assert out.status == "ok"
    assert out.current_week is not None and out.current_week.evenings_with_company == 1
    assert out.median_evenings == 3.0 and out.history_weeks == 3
    assert out.empty_evenings == [date(2026, 12, 12), date(2026, 12, 13)]
