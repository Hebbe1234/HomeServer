from datetime import UTC, date, datetime, timedelta

import pytest

from homeserver import timeline
from homeserver.core.config import Settings
from homeserver.store.repo import Record
from homeserver.timeline import TimelineEvent, get_timeline

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


class FakeClock:
    def now(self) -> datetime:
        return NOW


class FakeRepo:
    def __init__(self, records: list[Record]) -> None:
        self.records = records

    def list_records_between(
        self, source: str, kind: str, start: datetime, end: datetime
    ) -> list[Record]:
        return sorted(
            (
                r
                for r in self.records
                if r.source == source and r.kind == kind and start <= r.observed_at < end
            ),
            key=lambda r: r.observed_at,
        )

    def latest_record(self, source: str, kind: str) -> Record | None:
        rs = [r for r in self.records if r.source == source and r.kind == kind]
        return max(rs, key=lambda r: r.observed_at, default=None)


def obs(at: datetime, temp: float, code: int) -> Record:
    payload = {"temperature_c": temp, "weather_code": code, "wind_speed_kmh": 3.0}
    return Record("weather", "current", at.isoformat(), payload, at)


def cal(*events: dict) -> Record:
    return Record("gcal", "event_snapshot", "s", {"events": list(events)}, NOW)


def ev(i: str, summary: str, start: str, end: str, all_day: bool = False) -> dict:
    return {"id": i, "summary": summary, "start": start, "end": end, "all_day": all_day}


def run(records: list[Record], **kw):
    s = Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)
    return get_timeline(
        FakeRepo(records),  # type: ignore[arg-type]
        s,
        FakeClock(),
        kw.pop("start", date(2026, 1, 14)),
        kw.pop("end", date(2026, 1, 15)),
        **kw,
    )


def test_snow_day_yields_weather_event_naming_snow() -> None:
    day = datetime(2026, 1, 14, 9, 0, tzinfo=UTC)
    recs = [
        obs(day, -2.0, 3),
        obs(day + timedelta(hours=3), 1.0, 73),
        obs(day + timedelta(hours=6), -4.0, 61),
    ]
    [e] = run(recs, sources=["weather"])
    assert e.source == "weather"
    assert "snow" in e.summary
    assert "-4" in e.summary and "1" in e.summary
    assert e.time.isoformat() == "2026-01-14T00:00:00+01:00"


def test_weather_days_are_local() -> None:
    # 23:30 UTC on the 14th is 00:30 local on the 15th
    late = datetime(2026, 1, 14, 23, 30, tzinfo=UTC)
    [e] = run([obs(late, 0.0, 3)], start=date(2026, 1, 15), end=date(2026, 1, 15))
    assert e.time.date() == date(2026, 1, 15)
    assert run([obs(late, 0.0, 3)], start=date(2026, 1, 14), end=date(2026, 1, 14)) == []


def test_calendar_events_and_all_day_hint() -> None:
    rec = cal(
        ev("a", "Dentist", "2026-01-14T10:00:00+01:00", "2026-01-14T11:00:00+01:00"),
        ev("b", "Holiday", "2026-01-14", "2026-01-15", True),
        ev("c", "Later", "2026-01-20T10:00:00+01:00", "2026-01-20T11:00:00+01:00"),
    )
    events = run([rec], sources=["calendar"])
    assert [e.title for e in events] == ["Holiday", "Dentist"]
    assert events[0].time.isoformat() == "2026-01-14T00:00:00+01:00"
    assert "all_day" in events[0].summary
    assert "all_day" not in events[1].summary


def test_merged_sorted_and_limits() -> None:
    rec = cal(
        *[
            ev(
                str(i),
                f"E{i}",
                f"2026-01-14T{10 + i}:00:00+01:00",
                f"2026-01-14T{10 + i}:30:00+01:00",
            )
            for i in range(5)
        ]
    )
    w = obs(datetime(2026, 1, 14, 9, 0, tzinfo=UTC), 1.0, 0)
    events = run([rec, w])
    assert [e.source for e in events] == ["weather"] + ["calendar"] * 5
    assert [e.time for e in events] == sorted(e.time for e in events)
    assert len(run([rec, w], limit=3)) == 3
    capped = run([rec, w], per_source_limit=2)
    assert [e.source for e in capped].count("calendar") == 2


def test_failing_adapter_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a, **k):
        raise RuntimeError("nope")

    monkeypatch.setitem(timeline.ADAPTERS, "weather", boom)
    rec = cal(ev("a", "Dentist", "2026-01-14T10:00:00+01:00", "2026-01-14T11:00:00+01:00"))
    events = run([rec])
    assert [e.title for e in events] == ["Dentist"]


def test_no_raw_payload_fields() -> None:
    assert set(TimelineEvent.__dataclass_fields__) == {"time", "source", "kind", "title", "summary"}
