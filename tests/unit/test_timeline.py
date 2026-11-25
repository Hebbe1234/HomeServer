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


# ---- adapters: todoist, garmin, library, github ----

D14 = datetime(2026, 1, 14, 9, 0, tzinfo=UTC)


def rec(source: str, kind: str, ext: str, payload: dict, at: datetime) -> Record:
    return Record(source, kind, ext, payload, at)


def one(records: list[Record], source: str) -> list[TimelineEvent]:
    return run(records, sources=[source])


@pytest.mark.parametrize("source", ["todoist", "garmin", "library", "github"])
def test_adapters_registered_and_empty_without_data(source: str) -> None:
    assert source in timeline.ADAPTERS
    assert one([], source) == []


def test_todoist_completion_titles_only() -> None:
    explicit = rec(
        "todoist",
        "task_completed",
        "1@x",
        {"id": "1", "content": "Buy milk", "project_id": "p", "labels": ["secret"]},
        D14,
    )
    [e] = one([explicit], "todoist")
    assert (e.source, e.kind, e.title) == ("todoist", "task_completed", "Buy milk")
    assert "secret" not in e.summary and e.summary != "p"
    outside = rec(
        "todoist", "task_completed", "2@x", {"id": "2", "content": "Old"}, D14 - timedelta(days=9)
    )
    assert one([outside], "todoist") == []


def test_todoist_derived_from_snapshots_and_dedup() -> None:
    t = lambda i, c: {"id": i, "content": c, "project_id": "p", "labels": []}  # noqa: E731
    s1 = rec("todoist", "task_snapshot", "a", {"tasks": [t("1", "Gone"), t("2", "Dup")]}, D14)
    s2 = rec("todoist", "task_snapshot", "b", {"tasks": []}, D14 + timedelta(hours=2))
    dup = rec(
        "todoist", "task_completed", "2@x", {"id": "2", "content": "Dup"}, D14 + timedelta(hours=2)
    )
    assert sorted(e.title for e in one([s1, s2, dup], "todoist")) == ["Dup", "Gone"]


def test_garmin_activity_and_daily() -> None:
    act = rec(
        "garmin",
        "activity",
        "9",
        {"id": 9, "name": "Morning Run", "type": "running", "distance_m": 5200, "duration_s": 1800},
        D14,
    )
    daily = rec(
        "garmin",
        "daily_summary",
        "2026-01-14",
        {"day": "2026-01-14", "steps": 8123, "resting_hr": 52, "sleep_seconds": 20000},
        datetime(2026, 1, 13, 23, 0, tzinfo=UTC),
    )
    events = one([act, daily], "garmin")
    kinds = {e.kind: e for e in events}
    assert set(kinds) == {"activity", "daily_summary"}
    assert kinds["activity"].title == "Morning Run"
    assert "5.2 km" in kinds["activity"].summary and "30 min" in kinds["activity"].summary
    assert "8123" in kinds["daily_summary"].summary and "52" in kinds["daily_summary"].summary
    assert "sleep" not in kinds["daily_summary"].summary


def test_garmin_daily_with_missing_values() -> None:
    daily = rec(
        "garmin",
        "daily_summary",
        "2026-01-14",
        {"day": "2026-01-14", "steps": None, "resting_hr": None, "sleep_seconds": None},
        datetime(2026, 1, 13, 23, 0, tzinfo=UTC),
    )
    assert one([daily], "garmin") == []


def loan(i: str, title: str, due: str, loan_date: str | None = None) -> dict:
    return {"id": i, "title": title, "due": due, "loan_date": loan_date, "author": "Hidden Author"}


def snap(at: datetime, *loans: dict) -> Record:
    return rec("library", "library_snapshot", at.isoformat(), {"loans": list(loans)}, at)


def test_library_loan_return_and_due() -> None:
    s1 = snap(
        D14,
        loan("1", "Book A", "2026-01-15", "2026-01-14"),
        loan("2", "Book B", "2026-01-20", "2025-12-30"),
    )
    s2 = snap(D14 + timedelta(days=1), loan("2", "Book B", "2026-01-20", "2025-12-30"))
    events = {(e.kind, e.title): e for e in one([s1, s2], "library")}
    assert set(events) == {("loan", "Book A"), ("return", "Book A"), ("due", "Book A")}
    assert events[("loan", "Book A")].time.date() == date(2026, 1, 14)
    assert events[("return", "Book A")].time.date() == date(2026, 1, 15)
    assert events[("due", "Book A")].time.date() == date(2026, 1, 15)
    assert all("Hidden Author" not in e.summary for e in events.values())


def test_library_future_due_is_not_an_event() -> None:
    s = snap(D14, loan("2", "Book B", "2026-02-20", "2025-12-30"))
    assert one([s], "library") == []


def test_github_merged_prs_per_day() -> None:
    a = rec("github", "dev_activity", "a", {"backlog": 3, "ideas": 1, "merged_24h": 2}, D14)
    b = rec(
        "github",
        "dev_activity",
        "b",
        {"backlog": 3, "ideas": 1, "merged_24h": 4},
        D14 + timedelta(hours=5),
    )
    z = rec(
        "github",
        "dev_activity",
        "c",
        {"backlog": 3, "ideas": 1, "merged_24h": 0},
        D14 + timedelta(days=1),
    )
    [e] = one([a, b, z], "github")
    assert e.kind == "merged_prs" and "4" in e.title and e.time.date() == date(2026, 1, 14)


def test_new_adapters_leak_no_private_fields() -> None:
    recs = [
        rec(
            "todoist",
            "task_completed",
            "1@x",
            {"id": "1", "content": "T", "labels": ["l1"], "project_id": "pp"},
            D14,
        ),
        rec(
            "garmin",
            "activity",
            "9",
            {
                "id": 9,
                "name": "Run",
                "type": "running",
                "distance_m": 1000,
                "duration_s": 600,
                "avg_hr": 151,
                "calories": 777,
            },
            D14,
        ),
        snap(D14, loan("1", "Book", "2026-01-14", "2026-01-14")),
    ]
    for e in run(recs):
        text = f"{e.title} {e.summary}"
        for private in ("l1", "pp", "151", "777", "Hidden Author"):
            assert private not in text


# ---- timeline_page: truncated flag and sources_missing ----


def page(records: list[Record], **kw):
    s = Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)
    return timeline.get_timeline_page(
        FakeRepo(records),  # type: ignore[arg-type]
        s,
        FakeClock(),
        kw.pop("start", date(2026, 1, 14)),
        kw.pop("end", date(2026, 1, 15)),
        **kw,
    )


def test_page_truncated_and_sources_missing() -> None:
    rec5 = cal(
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
    result = page([rec5], sources=["calendar", "garmin"])
    assert result.truncated is False
    assert result.sources_missing == ["garmin"]
    assert page([rec5], sources=["calendar"], limit=3).truncated is True
    assert page([rec5], sources=["calendar"], per_source_limit=2).truncated is True
    assert len(page([rec5], sources=["calendar"], limit=3).events) == 3


def test_page_failing_adapter_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a, **k):
        raise RuntimeError("nope")

    monkeypatch.setitem(timeline.ADAPTERS, "weather", boom)
    assert page([], sources=["weather"]).sources_missing == ["weather"]


# ---- find_days ----


def find(records: list[Record], condition: str, **kw):
    s = Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)
    return timeline.find_days(
        FakeRepo(records),  # type: ignore[arg-type]
        s,
        FakeClock(),
        condition,
        **kw,
    )


def weather_day(day: int, code: int, temp: float = 2.0) -> Record:
    return obs(datetime(2026, 1, day, 9, 0, tzinfo=UTC), temp, code)


def test_find_days_snow_returns_that_days_events_newest_first() -> None:
    recs = [
        weather_day(5, 73),
        weather_day(9, 61),
        weather_day(12, 71),
        cal(ev("a", "Sledding", "2026-01-12T10:00:00+01:00", "2026-01-12T11:00:00+01:00")),
        rec(
            "todoist",
            "task_completed",
            "1@x",
            {"id": "1", "content": "Shovel"},
            datetime(2026, 1, 12, 8, 0, tzinfo=UTC),
        ),
        rec(
            "garmin",
            "activity",
            "9",
            {
                "id": 9,
                "name": "Snow walk",
                "type": "walking",
                "distance_m": 2000,
                "duration_s": 1200,
            },
            datetime(2026, 1, 12, 14, 0, tzinfo=UTC),
        ),
    ]
    result = find(recs, "snow")
    assert [d.day for d in result.days] == [date(2026, 1, 12), date(2026, 1, 5)]
    titles = {e.title for e in result.days[0].events}
    assert {"Sledding", "Shovel", "Snow walk"} <= titles
    assert result.truncated is False


def test_find_days_other_weather_conditions() -> None:
    recs = [weather_day(5, 0, 5.0), weather_day(6, 63), weather_day(7, 3, -3.0)]
    assert [d.day for d in find(recs, "rain").days] == [date(2026, 1, 6)]
    assert [d.day for d in find(recs, "frost").days] == [date(2026, 1, 7)]
    assert [d.day for d in find(recs, "clear").days] == [date(2026, 1, 5)]


def test_find_days_activity_type() -> None:
    def act(i: int, kind: str, day: int) -> Record:
        p = {"id": i, "name": kind, "type": kind, "distance_m": 1000, "duration_s": 600}
        return rec("garmin", "activity", str(i), p, datetime(2026, 1, day, 9, 0, tzinfo=UTC))

    recs = [act(1, "running", 3), act(2, "cycling", 4), act(3, "running", 8)]
    assert [d.day for d in find(recs, "activity", activity_type="running").days] == [
        date(2026, 1, 8),
        date(2026, 1, 3),
    ]
    assert len(find(recs, "activity").days) == 3


def test_find_days_poor_sleep_threshold() -> None:
    def daily(day: int, secs: int | None) -> Record:
        return rec(
            "garmin",
            "daily_summary",
            f"2026-01-{day:02d}",
            {"day": f"2026-01-{day:02d}", "sleep_seconds": secs, "steps": 1, "resting_hr": 50},
            datetime(2026, 1, day, 0, 0, tzinfo=UTC),
        )

    recs = [daily(3, 5 * 3600), daily(4, 7 * 3600), daily(5, None), daily(6, 6 * 3600 - 1)]
    assert [d.day for d in find(recs, "poor_sleep").days] == [date(2026, 1, 6), date(2026, 1, 3)]


def test_find_days_library_due() -> None:
    s = snap(
        datetime(2026, 1, 10, 9, 0, tzinfo=UTC),
        loan("1", "Book", "2026-01-12"),
        loan("2", "Future", "2026-02-01"),
    )
    result = find([s], "library_due")
    assert [d.day for d in result.days] == [date(2026, 1, 12)]
    assert any(e.kind == "due" for e in result.days[0].events)


def test_find_days_caps_at_30_and_truncates() -> None:
    recs = [
        obs(datetime(2026, 1, 15, 9, 0, tzinfo=UTC) - timedelta(days=n), 0.0, 73)
        for n in range(1, 40)
    ]
    result = find(recs, "snow", lookback_days=60)
    assert len(result.days) == 30
    assert result.truncated is True
    assert result.days[0].day > result.days[-1].day


def test_find_days_respects_lookback() -> None:
    assert find([weather_day(1, 73)], "snow", lookback_days=3).days == []


def test_find_days_empty_and_unknown_condition() -> None:
    assert find([], "snow").days == []
    with pytest.raises(
        ValueError, match=r"snow.*rain.*frost.*clear.*activity.*poor_sleep.*library_due"
    ):
        find([], "hail")
