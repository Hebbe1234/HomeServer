from dataclasses import dataclass
from datetime import date

from homeserver.core.config import Settings
from homeserver.horizon import HorizonPick, build_horizon

TODAY = date(2026, 12, 1)  # a Tuesday


@dataclass(frozen=True)
class Ev:
    summary: str
    start: str
    all_day: bool = False


@dataclass(frozen=True)
class Person:
    name: str
    birth_month: int
    birth_day: int


def _settings(**kw: object) -> Settings:
    return Settings(database_url="postgresql://x/y", home_lat=1.0, home_lon=2.0, **kw)  # type: ignore[arg-type]


def test_keyword_hit_is_case_insensitive_substring() -> None:
    events = [
        Ev("Meeting", "2026-12-02T10:00:00+01:00"),
        Ev("KONCERT i Musikhuset", "2026-12-11T20:00:00+01:00"),
    ]
    result = build_horizon(events, [], [], _settings(), TODAY)
    assert result.next is not None
    assert result.next.title == "KONCERT i Musikhuset"
    assert result.next.date == date(2026, 12, 11)
    assert result.next.days_until == 10
    assert result.next.source == "calendar"
    assert result.empty is False


def test_all_day_event_and_utc_offset_use_home_date() -> None:
    events = [Ev("Ferie", "2026-12-20", all_day=True), Ev("Fest", "2026-12-05T23:30:00+00:00")]
    result = build_horizon(events, [], [], _settings(), TODAY)
    assert [i.title for i in result.items] == ["Fest", "Ferie"]
    assert result.items[0].date == date(2026, 12, 6)  # 00:30 in Copenhagen


def test_birthday_counts_and_is_earliest() -> None:
    people = [Person("Anna", 12, 5), Person("Ben", 12, 25)]
    events = [Ev("Dinner", "2026-12-10T18:00:00+01:00")]
    result = build_horizon(events, people, [], _settings(), TODAY)
    assert result.next is not None
    assert (result.next.title, result.next.source, result.next.days_until) == (
        "Anna's birthday",
        "birthday",
        4,
    )
    assert [i.source for i in result.items] == ["birthday", "calendar", "birthday"]


def test_birthday_wraps_to_next_year_and_today_is_zero() -> None:
    result = build_horizon([], [Person("Cy", 12, 1), Person("Di", 1, 3)], [], _settings(), TODAY)
    assert result.items[0].days_until == 0
    assert result.items[1].date == date(2027, 1, 3)


def test_picks_are_nice_items() -> None:
    picks = [HorizonPick("Symfoniorkestret", date(2026, 12, 11))]
    result = build_horizon([], [], picks, _settings(), TODAY)
    assert result.next is not None
    assert (result.next.title, result.next.source) == ("Symfoniorkestret", "pick")


def test_nothing_is_empty() -> None:
    result = build_horizon([Ev("Meeting", "2026-12-02T10:00:00+01:00")], [], [], _settings(), TODAY)
    assert result.next is None
    assert result.items == []
    assert result.empty is True
    assert result.empty_days == 14


def test_boundary_day_exactly_threshold_is_not_empty() -> None:
    on = [Ev("Fest", "2026-12-15T19:00:00+01:00")]  # 14 days
    after = [Ev("Fest", "2026-12-16T19:00:00+01:00")]  # 15 days
    assert build_horizon(on, [], [], _settings(), TODAY).empty is False
    result = build_horizon(after, [], [], _settings(), TODAY)
    assert result.empty is True
    assert result.next is not None and result.next.days_until == 15  # still shown as next


def test_threshold_is_configurable() -> None:
    events = [Ev("Fest", "2026-12-04T19:00:00+01:00")]
    assert build_horizon(events, [], [], _settings(horizon_empty_days=2), TODAY).empty is True
    assert build_horizon(events, [], [], _settings(horizon_empty_days=3), TODAY).empty is False


def test_keywords_are_configurable() -> None:
    events = [Ev("Padel", "2026-12-02T18:00:00+01:00"), Ev("Fest", "2026-12-03T18:00:00+01:00")]
    result = build_horizon(events, [], [], _settings(horizon_keywords="padel"), TODAY)
    assert [i.title for i in result.items] == ["Padel"]


def test_past_events_from_stale_calendar_data_are_ignored() -> None:
    events = [Ev("Koncert", "2026-11-28T20:00:00+01:00"), Ev("Ferie", "2026-11-20", all_day=True)]
    result = build_horizon(events, [], [], _settings(), TODAY)
    assert result.next is None
    assert result.empty is True


def test_items_are_capped_at_five() -> None:
    events = [Ev("Fest", f"2026-12-{d:02d}T19:00:00+01:00") for d in range(2, 12)]
    result = build_horizon(events, [], [], _settings(), TODAY)
    assert len(result.items) == 5
    assert result.items[0].days_until == 1


def test_nice_days_and_longest_empty_stretch() -> None:
    from homeserver.horizon import longest_empty_stretch, nice_days

    first, last = date(2026, 11, 16), date(2026, 11, 22)
    events = [
        Ev("Koncert", "2026-11-18T20:00:00+01:00"),  # day 3
        Ev("Meeting", "2026-11-17T10:00:00+01:00"),
        Ev("Fest", "2026-11-30T20:00:00+01:00"),  # outside
    ]
    nice = nice_days(events, [Person("Lise", 11, 22)], _settings(), first, last)
    assert nice == {date(2026, 11, 18), date(2026, 11, 22)}
    assert longest_empty_stretch(first, last, nice) == 3  # Thu-Sat
    assert longest_empty_stretch(first, last, set()) == 7
    assert longest_empty_stretch(first, last, {first, last}) == 5
