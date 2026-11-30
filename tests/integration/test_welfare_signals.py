from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from homeserver.core.config import Settings as _Settings
from homeserver.sources.base import Record
from homeserver.store.repo import Repository
from homeserver.welfare import last_signs_of_life


def Settings(**kw: Any) -> _Settings:
    return _Settings(database_url="postgresql://u@h/db", home_lat=55.7, home_lon=12.5, **kw)


NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
MAC = "aa:bb:cc:dd:ee:ff"


def ago(**kw: float) -> datetime:
    return NOW - timedelta(**kw)


def test_no_data_gives_none_for_every_signal(session: Session) -> None:
    out = last_signs_of_life(Repository(session), Settings(), NOW)
    assert set(out) == {
        "presence",
        "todoist",
        "checkin",
        "github",
        "claude_usage",
        "garmin",
        "im_fine",
    }
    assert all(v is None for v in out.values())


def test_latest_timestamp_per_signal(session: Session) -> None:
    repo = Repository(session)
    r = repo.upsert_record
    r(Record("network", "presence_change", "1", {"mac": MAC, "online": False}, ago(hours=30)))
    r(Record("network", "presence_change", "2", {"mac": MAC, "online": True}, ago(hours=20)))
    r(Record("network", "presence_change", "3", {"mac": "11:22", "online": True}, ago(hours=1)))
    r(Record("todoist", "task_completed", "t1", {"id": "t1"}, ago(hours=9)))
    r(Record("todoist", "task_completed", "t2", {"id": "t2"}, ago(hours=7)))
    r(Record("checkin", "checkin", "2026-11-30", {"mood": 3, "energy": 3}, ago(hours=40)))
    r(Record("github", "dev_activity", "a", {"merged_24h": 2}, ago(hours=15)))
    r(Record("github", "dev_activity", "b", {"merged_24h": 0}, ago(hours=2)))
    r(Record("claude_usage", "usage_hour", "u1", {"hour": "x"}, ago(hours=5)))
    r(Record("claude_usage", "usage_offset", "f", {"offset": 1}, ago(hours=1)))
    r(Record("garmin", "activity", "g1", {}, ago(hours=60)))
    r(Record("garmin", "daily_summary", "d1", {"steps": 4000}, ago(hours=11)))
    r(Record("garmin", "daily_summary", "d2", {"steps": 0}, ago(hours=3)))
    r(Record("welfare", "im_fine", "x", {}, ago(hours=4)))
    session.flush()
    out = last_signs_of_life(repo, Settings(presence_device_macs=MAC), NOW)
    assert out == {
        "presence": ago(hours=20),
        "todoist": ago(hours=7),
        "checkin": ago(hours=40),
        "github": ago(hours=15),
        "claude_usage": ago(hours=5),
        "garmin": ago(hours=11),
        "im_fine": ago(hours=4),
    }


def test_todoist_completion_derived_from_snapshots(session: Session) -> None:
    repo = Repository(session)
    task = {"id": "t9", "content": "x", "project_id": "p"}
    repo.upsert_record(Record("todoist", "task_snapshot", "s1", {"tasks": [task]}, ago(hours=8)))
    repo.upsert_record(Record("todoist", "task_snapshot", "s2", {"tasks": []}, ago(hours=6)))
    session.flush()
    assert last_signs_of_life(repo, Settings(), NOW)["todoist"] == ago(hours=6)
