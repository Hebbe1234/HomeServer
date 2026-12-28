from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, delete
from sqlalchemy.orm import Session

from homeserver.core.config import Settings
from homeserver.dark_launches import ENTRIES, KIND, SOURCE, record_snapshot
from homeserver.store.db import OpenRepo, make_open_repo
from homeserver.store.models import RecordRow


@pytest.fixture(autouse=True)
def _clean(engine: Engine) -> None:
    with Session(engine) as s:
        s.execute(delete(RecordRow).where(RecordRow.source == SOURCE))
        s.commit()


D1 = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)


def _settings(**extra: object) -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql://u@h/db",
        home_lat=55.68,
        home_lon=12.57,
        nature_enabled=False,
        whats_on_enabled=False,
        **extra,
    )


def _payload(open_repo: OpenRepo, name: str, day: str) -> dict:
    with open_repo() as repo:
        for r in repo.list_records(SOURCE, KIND):
            if r.external_id == f"{name}|{day}":
                return r.payload
    raise AssertionError("missing record")


def test_one_record_per_entry_and_rerun_same_day_does_not_duplicate(engine: Engine) -> None:
    open_repo = make_open_repo(engine)
    record_snapshot(_settings(), open_repo, D1)
    record_snapshot(_settings(), open_repo, D1 + timedelta(hours=3))
    with open_repo() as repo:
        recs = repo.list_records(SOURCE, KIND)
    assert len(recs) == len(ENTRIES)
    assert {r.external_id for r in recs} == {f"{e.name}|2026-12-20" for e in ENTRIES}


def test_dark_days_count_from_first_dark_and_missing_names_are_stored(engine: Engine) -> None:
    open_repo = make_open_repo(engine)
    record_snapshot(_settings(), open_repo, D1)
    record_snapshot(_settings(), open_repo, D1 + timedelta(days=3))
    p = _payload(open_repo, "todoist", "2026-12-23")
    assert p["first_dark"] == "2026-12-20" and p["dark_days"] == 3
    assert p["missing"] == ["todoist_token"] and p["regressed"] is False


def test_regressed_when_registered_before_and_dark_now_then_streak_restarts(engine: Engine) -> None:
    open_repo = make_open_repo(engine)
    from pydantic import SecretStr

    record_snapshot(_settings(todoist_token=SecretStr("t")), open_repo, D1)
    assert _payload(open_repo, "todoist", "2026-12-20")["dark_days"] == 0
    record_snapshot(_settings(), open_repo, D1 + timedelta(days=1))
    p = _payload(open_repo, "todoist", "2026-12-21")
    assert p["regressed"] is True and p["first_dark"] == "2026-12-21" and p["dark_days"] == 0
    record_snapshot(_settings(), open_repo, D1 + timedelta(days=2))
    assert _payload(open_repo, "todoist", "2026-12-22")["dark_days"] == 1


def test_parked_flag_is_stored(engine: Engine) -> None:
    open_repo = make_open_repo(engine)
    record_snapshot(_settings(dark_launch_parked="jellyfin"), open_repo, D1)
    assert _payload(open_repo, "jellyfin", "2026-12-20")["parked"] is True
    assert _payload(open_repo, "todoist", "2026-12-20")["parked"] is False
