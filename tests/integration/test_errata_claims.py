from datetime import UTC, date, datetime, timedelta

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect, select
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.errata import record_claim
from homeserver.queries import BriefResult, get_brief
from homeserver.sources.base import Record
from homeserver.store.models import ClaimRow
from homeserver.store.repo import Repository
from tests.helpers import FixedClock
from tests.integration.conftest import REPO_ROOT

NOW = datetime(2026, 12, 1, 17, 0, tzinfo=UTC)  # 18:00 Copenhagen, dark, clear
DAY = date(2026, 12, 1)


def _brief(session: Session, database_url: str) -> BriefResult:
    settings = Settings(database_url=database_url, home_lat=55.68, home_lon=12.57)
    return get_brief(Repository(session), settings, FixedClock(NOW))


def _claims(session: Session, kind: str) -> list[ClaimRow]:
    return list(session.scalars(select(ClaimRow).where(ClaimRow.kind == kind)))


def _seed_sky(repo: Repository) -> None:
    for i in range(8):
        t = NOW + timedelta(hours=3 * (i - 1))
        repo.upsert_record(Record("space_weather", "kp", t.isoformat(), {"kp": 6}, t))
    hours = [
        {"time": (NOW.replace(minute=0) + timedelta(hours=i)).isoformat(), "pct": 10}
        for i in range(30)
    ]
    payload = {"cloud_hours": hours, "temperature_c": 2.0, "wind_kmh": 5.0, "weather_code": 0}
    repo.upsert_record(Record("weather", "current", NOW.isoformat(), payload, NOW))


def _seed_prices(repo: Repository) -> None:
    start = datetime(2026, 11, 30, 23, 0, tzinfo=UTC)  # local midnight
    for h in range(48):
        at = start + timedelta(hours=h)
        price = 0.5 if 2 <= h <= 4 else 2.0
        payload = {"area": "DK1", "dkk_per_kwh": price}
        repo.upsert_record(Record("electricity", "spot_price", at.isoformat(), payload, at))
    repo.mark_success("electricity", NOW)


def _seed_commute(repo: Repository) -> None:
    at = NOW - timedelta(minutes=5)
    payload = {
        "direction": "home_to_work",
        "travel_seconds": 1500,
        "no_traffic_seconds": 1400,
        "delay_seconds": 100,
    }
    repo.upsert_record(Record("commute", "drive_time", at.isoformat(), payload, at))
    repo.mark_success("commute", NOW)
    event = {
        "id": "e1",
        "summary": "Meeting",
        "start": (NOW + timedelta(hours=2)).isoformat(),
        "end": (NOW + timedelta(hours=3)).isoformat(),
        "all_day": False,
    }
    repo.upsert_record(Record("gcal", "event_snapshot", "s", {"events": [event]}, NOW))
    repo.mark_success("gcal", NOW)


def test_record_claim_is_idempotent(session: Session) -> None:
    assert record_claim(session, "k", DAY, {"a": 1}, "g", NOW) is True
    assert record_claim(session, "k", DAY, {"a": 2}, "g", NOW) is False
    assert record_claim(session, "k", DAY + timedelta(days=1), {"a": 1}, "g", NOW) is True
    assert record_claim(session, "k", DAY, {"a": 1}, "other", NOW) is True
    rows = _claims(session, "k")
    assert len(rows) == 3
    first = next(r for r in rows if r.subject_date == DAY and r.grader_key == "g")
    assert first.value == {"a": 1}
    assert first.outcome is None and first.graded_at is None


def test_brief_records_one_sky_claim_per_day(session: Session, database_url: str) -> None:
    _seed_sky(Repository(session))
    first = _brief(session, database_url)
    second = _brief(session, database_url)
    assert first.sky == second.sky and first.sky is not None
    rows = _claims(session, "sky_tonight")
    assert len(rows) == 1
    assert rows[0].subject_date == DAY and rows[0].grader_key == "cloud_cover"
    assert rows[0].value["kind"] == "aurora" and rows[0].value["cloud_pct"] == 10


def test_brief_records_one_cheapest_hours_claim_per_day(
    session: Session, database_url: str
) -> None:
    _seed_prices(Repository(session))
    first = _brief(session, database_url)
    _brief(session, database_url)
    assert first.power is not None and first.power.cheapest_start == "02:00"
    rows = _claims(session, "cheapest_hours")
    assert len(rows) == 1
    assert rows[0].subject_date == DAY and rows[0].grader_key == "price_hourly"


def test_brief_records_one_commute_claim_per_day(session: Session, database_url: str) -> None:
    _seed_commute(Repository(session))
    first = _brief(session, database_url)
    _brief(session, database_url)
    assert first.commute is not None and first.commute.minutes == 25
    rows = _claims(session, "commute_verdict")
    assert len(rows) == 1
    assert rows[0].grader_key == "home_to_work" and rows[0].value["minutes"] == 25


def test_empty_brief_records_no_claims(session: Session, database_url: str) -> None:
    _brief(session, database_url)
    assert session.scalars(select(ClaimRow)).all() == []


def test_migration_creates_and_drops_claim(engine: Engine, database_url: str) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    assert "claim" in inspect(engine).get_table_names()
    uniques = {u["name"] for u in inspect(engine).get_unique_constraints("claim")}
    assert "uq_claim_kind_date_grader" in uniques
    try:
        command.downgrade(config, "0025")
        assert "claim" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "claim" in inspect(engine).get_table_names()
