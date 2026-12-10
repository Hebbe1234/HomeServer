from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.queries import get_event_dossier
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def test_dossier_gathers_history_people_and_forecast(database_url: str, session: Session) -> None:
    settings = Settings(database_url=database_url, home_lat=57.05, home_lon=9.92)
    repo = Repository(session)
    event = {
        "id": "e1",
        "summary": "Dinner Jonas",
        "start": "2026-12-02T18:00:00+01:00",
        "end": "2026-12-02T20:00:00+01:00",
        "all_day": False,
    }
    past = {
        **event,
        "id": "h1",
        "start": "2026-10-01T18:00:00+02:00",
        "end": "2026-10-01T21:00:00+02:00",
    }
    repo.upsert_record(Record("gcal", "event_snapshot", "s", {"events": [event]}, NOW))
    repo.upsert_record(Record("gcal", "event_history", "h1@x", past, NOW - timedelta(days=60)))
    hours = [
        {
            "time": (NOW + timedelta(hours=i)).replace(tzinfo=None).isoformat(timespec="minutes"),
            "temp_c": 2.0,
            "precip_mm": 0.0,
            "wind_kmh": 9.0,
        }
        for i in range(48)
    ]
    repo.upsert_record(
        Record(
            "weather_forecast",
            "forecast_snapshot",
            "best_match-2026-12-01",
            {"model": "best_match", "day": "2026-12-01", "hours": hours},
            NOW,
        )
    )
    repo.add_person("Jonas", 12, 20, 1990, None, NOW)
    session.flush()

    dossier = get_event_dossier(repo, settings, FixedClock(NOW), "e1")

    assert dossier is not None
    assert dossier.previous is not None and dossier.previous.count == 1
    assert dossier.previous.typical_minutes == 180
    assert dossier.birthday is not None and dossier.birthday.days_after_event == 18
    assert dossier.weather is not None and dossier.weather.temp_c == 2.0


def test_unknown_event_id_gives_none(database_url: str, session: Session) -> None:
    settings = Settings(database_url=database_url, home_lat=57.05, home_lon=9.92)
    assert get_event_dossier(Repository(session), settings, FixedClock(NOW), "nope") is None


def _seed_related(session: Session) -> Repository:
    from datetime import date

    from homeserver.store.repo import SearchDoc

    repo = Repository(session)
    event = {
        "id": "e1",
        "summary": "Fyrtårn besøg",
        "start": "2026-12-02T18:00:00+01:00",
        "end": "2026-12-02T20:00:00+01:00",
        "all_day": False,
    }
    repo.upsert_record(Record("gcal", "event_snapshot", "s", {"events": [event]}, NOW))
    repo.sync_search_source(
        "calendar",
        [
            SearchDoc("e1@2026-12-02T18:00:00+01:00", "Fyrtårn besøg", "18:00", date(2026, 12, 2)),
            SearchDoc("old@x", "Fyrtårn besøg", "18:00", date(2026, 10, 1)),
            SearchDoc("new@x", "Fyrtårn middag", "18:00", date(2026, 12, 20)),
        ],
    )
    repo.sync_search_source(
        "todoist", [SearchDoc("t1", "Køb bog om fyrtårne", "", date(2026, 11, 1), None)]
    )
    session.flush()
    return repo


def test_related_hits_exclude_self_and_past_calendar(database_url: str, session: Session) -> None:
    repo = _seed_related(session)
    settings = Settings(database_url=database_url, home_lat=57.05, home_lon=9.92)

    dossier = get_event_dossier(repo, settings, FixedClock(NOW), "e1")

    assert dossier is not None
    refs = {r.ref for r in dossier.related}
    assert refs == {"new@x", "t1"}


def test_related_empty_without_hits(database_url: str, session: Session) -> None:
    repo = Repository(session)
    event = {
        "id": "e2",
        "summary": "Zzyzx",
        "start": "2026-12-02T18:00:00+01:00",
        "end": "2026-12-02T20:00:00+01:00",
        "all_day": False,
    }
    repo.upsert_record(Record("gcal", "event_snapshot", "s", {"events": [event]}, NOW))
    session.flush()

    dossier = get_event_dossier(
        repo,
        Settings(database_url=database_url, home_lat=57.05, home_lon=9.92),
        FixedClock(NOW),
        "e2",
    )

    assert dossier is not None and dossier.related == ()


def test_related_search_failure_degrades(
    database_url: str, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _seed_related(session)

    def boom(*a: object, **k: object) -> None:
        raise RuntimeError("search down")

    monkeypatch.setattr("homeserver.search.query.search", boom)

    dossier = get_event_dossier(
        repo,
        Settings(database_url=database_url, home_lat=57.05, home_lon=9.92),
        FixedClock(NOW),
        "e1",
    )

    assert dossier is not None and dossier.related == ()


def _dinner(id_: str, day: str) -> dict[str, object]:
    return {
        "id": id_,
        "summary": "Dinner out",
        "start": f"{day}T18:00:00+01:00",
        "end": f"{day}T21:00:00+01:00",
        "all_day": False,
    }


def seed_price_history(repo: Repository, with_spend: bool = True) -> None:
    repo.upsert_record(
        Record("gcal", "event_snapshot", "s", {"events": [_dinner("e9", "2026-12-04")]}, NOW)
    )
    for i, day in enumerate(["2026-09-05", "2026-10-03", "2026-11-07"]):
        repo.upsert_record(Record("gcal", "event_history", f"h{i}@x", _dinner(f"h{i}", day), NOW))
    if not with_spend:
        return
    rows = [
        ("t1", "2026-09-05", -200.0, "Eating out", False),
        ("t2", "2026-10-03", -300.0, "Eating out", False),
        ("t3", "2026-11-08", -480.0, "Fun", False),
        ("t4", "2026-11-07", -900.0, "Eating out", True),  # deleted
        ("t5", "2026-11-07", -50.0, "Rent", False),  # not discretionary
    ]
    for tid, day, amount, cat, deleted in rows:
        payload = {
            "id": tid,
            "date": day,
            "amount": amount,
            "category_id": "c",
            "category_name": cat,
            "deleted": deleted,
            "splits": [],
        }
        repo.upsert_record(Record("ynab", "transaction", tid, payload, NOW))


def test_dossier_has_a_price_tag_from_earlier_occurrences(
    database_url: str, session: Session
) -> None:
    settings = Settings(database_url=database_url, home_lat=57.05, home_lon=9.92)
    repo = Repository(session)
    seed_price_history(repo)
    session.flush()

    dossier = get_event_dossier(repo, settings, FixedClock(NOW), "e9")

    assert dossier is not None and dossier.price is not None
    assert (dossier.price.median, dossier.price.low, dossier.price.high) == (300.0, 200.0, 480.0)
    assert dossier.price.samples == 3


def test_dossier_has_no_price_without_spend(database_url: str, session: Session) -> None:
    settings = Settings(database_url=database_url, home_lat=57.05, home_lon=9.92)
    repo = Repository(session)
    seed_price_history(repo, with_spend=False)
    session.flush()

    dossier = get_event_dossier(repo, settings, FixedClock(NOW), "e9")

    assert dossier is not None and dossier.price is None
