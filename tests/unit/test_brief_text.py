from datetime import date

import pytest

from homeserver.brief import brief_heads_up, dossier_lines, render_brief_text
from homeserver.dossier import BirthdaySection, Dossier, PreviousSection, WeatherSection
from homeserver.horizon import Horizon, HorizonItem
from homeserver.queries import (
    BriefBirthday,
    BriefCommute,
    BriefItem,
    BriefLoan,
    BriefPower,
    BriefResult,
    BriefWeather,
)

TODAY = date(2026, 11, 23)


def brief(**kw: object) -> BriefResult:
    base: dict[str, object] = {
        "date": TODAY,
        "weather": None,
        "events": [],
        "tasks_due": [],
        "tasks_overdue_count": 0,
        "library_due_soon": [],
        "sections_missing": [],
    }
    return BriefResult(**{**base, **kw})  # type: ignore[arg-type]


def test_busy_day() -> None:
    result = brief(
        weather=BriefWeather(8.4, 61),
        events=[
            BriefItem(None, "Holiday"),
            BriefItem("13:00", "Lunch"),
            BriefItem("09:00", "Standup"),
        ],
        tasks_due=[BriefItem("15:00", "Call bank"), BriefItem(None, "Buy milk")],
    )

    assert render_brief_text(result) == (
        "First up: 09:00 Standup.\n"
        "8 C, light rain.\n"
        "Today: 09:00 Standup, 13:00 Lunch, Holiday (all day), Call bank (due 15:00), Buy milk."
    )


def test_empty_day() -> None:
    assert render_brief_text(brief()) == "Nothing planned today."


def test_empty_day_with_weather() -> None:
    assert render_brief_text(brief(weather=BriefWeather(-1.6, 71))) == (
        "Nothing planned today.\n-2 C, light snow."
    )


def test_single_task_named() -> None:
    assert render_brief_text(brief(tasks_due=[BriefItem(None, "Læs")])) == (
        "1 task due today.\nToday: Læs."
    )


LOAN_TODAY = BriefLoan("Dune", date(2026, 11, 23), 0)
LOAN_LATE = BriefLoan("Emma", date(2026, 11, 20), -3)
LOAN_SOON = BriefLoan("Ulysses", date(2026, 11, 25), 2)


@pytest.mark.parametrize(
    ("kw", "lead"),
    [
        (
            {
                "tasks_overdue_count": 2,
                "library_due_soon": [LOAN_TODAY],
                "events": [BriefItem("09:00", "Standup")],
                "tasks_due": [BriefItem(None, "A")],
            },
            "2 tasks overdue.",
        ),
        (
            {
                "library_due_soon": [LOAN_SOON, LOAN_TODAY],
                "events": [BriefItem("09:00", "Standup")],
            },
            "Library: Dune due today.",
        ),
        ({"library_due_soon": [LOAN_LATE]}, "Library: Emma overdue."),
        (
            {"events": [BriefItem("09:00", "Standup")], "tasks_due": [BriefItem(None, "A")]},
            "First up: 09:00 Standup.",
        ),
        (
            {"events": [BriefItem(None, "Holiday")], "tasks_due": [BriefItem(None, "A")]},
            "1 task due today.",
        ),
        ({"tasks_due": [BriefItem(None, "A"), BriefItem(None, "B")]}, "2 tasks due today."),
        ({"events": [BriefItem(None, "Holiday")]}, "Nothing planned today."),
        ({"library_due_soon": [LOAN_SOON]}, "Nothing planned today."),
        ({}, "Nothing planned today."),
    ],
)
def test_lead_priority(kw: dict[str, object], lead: str) -> None:
    assert render_brief_text(brief(**kw)).splitlines()[0] == lead


def test_overdue_tasks() -> None:
    result = brief(tasks_due=[BriefItem(None, "A")], tasks_overdue_count=1)

    assert render_brief_text(result) == "1 task overdue.\nToday: A."


def test_item_cap_and_more() -> None:
    result = brief(events=[BriefItem(f"0{i}:00", f"E{i}") for i in range(1, 8)])

    assert render_brief_text(result).splitlines()[-1] == (
        "Today: 01:00 E1, 02:00 E2, 03:00 E3, 04:00 E4, 05:00 E5, +2 more."
    )


def test_exactly_cap_has_no_more() -> None:
    result = brief(events=[BriefItem(f"0{i}:00", f"E{i}") for i in range(1, 6)])

    assert "more" not in render_brief_text(result)


def test_library_due_soon() -> None:
    result = brief(
        library_due_soon=[
            BriefLoan("A", date(2026, 11, 25), 2),
            BriefLoan("B", date(2026, 11, 23), 0),
            BriefLoan("C", date(2026, 11, 20), -3),
        ]
    )

    assert render_brief_text(result).splitlines()[1:] == [
        "Library: 3 loans, 1 overdue, 1 due today, next due in 2 days."
    ]


def test_single_loan_due_in_two_days() -> None:
    result = brief(library_due_soon=[BriefLoan("A", date(2026, 11, 25), 2)])

    assert render_brief_text(result) == "Nothing planned today.\nLibrary: 1 loan due in 2 days."


def test_missing_sources() -> None:
    result = brief(sections_missing=["todoist", "gcal"])

    assert render_brief_text(result) == (
        "Nothing planned today.\nNo current data from: todoist, gcal."
    )


def test_at_most_six_lines() -> None:
    result = brief(
        weather=BriefWeather(1.0, 0),
        events=[BriefItem("09:00", "A")],
        tasks_due=[BriefItem(None, "B")],
        tasks_overdue_count=1,
        library_due_soon=[LOAN_TODAY],
        sections_missing=["gcal"],
    )

    assert len(render_brief_text(result).splitlines()) <= 6


def test_unknown_weather_code() -> None:
    assert "12 C, unknown conditions." in render_brief_text(brief(weather=BriefWeather(12.0, 1234)))


def test_weather_line_with_high_low_wind_and_hint() -> None:
    result = brief(
        weather=BriefWeather(8.4, 61, wind_kmh=12.2, high_c=10.1, low_c=4.6, hint="umbrella")
    )

    assert render_brief_text(result).splitlines()[1] == (
        "8 C (high 10, low 5), light rain, wind 12 km/h. Take an umbrella."
    )


def test_weather_line_warm_hint() -> None:
    result = brief(weather=BriefWeather(-2.0, 71, hint="warm"))

    assert render_brief_text(result).splitlines()[1] == "-2 C, light snow. Dress warm."


def test_extra_lines_absent_without_data() -> None:
    assert render_brief_text(brief()) == "Nothing planned today."


def test_extra_lines() -> None:
    result = brief(
        power=BriefPower("02:00", "04:00", True),
        commute=BriefCommute(25, "09:00"),
        birthdays=[BriefBirthday("Anna", 0), BriefBirthday("Bo", 2)],
    )

    assert render_brief_text(result).splitlines()[1:] == [
        "Commute: about 25 min before 09:00.",
        "Birthday: Anna today, Bo in 2 days.",
        "Power: cheapest 02:00-04:00. Expensive right now.",
    ]


def test_cap_of_six_lines_drops_lowest_priority_first() -> None:
    result = brief(
        weather=BriefWeather(8.4, 61),
        events=[BriefItem("09:00", "Standup")],
        library_due_soon=[LOAN_SOON],
        power=BriefPower("02:00", "04:00", False),
        commute=BriefCommute(25, "09:00"),
        birthdays=[BriefBirthday("Anna", 0)],
        sections_missing=["gcal"],
    )

    lines = render_brief_text(result).splitlines()

    assert len(lines) == 6
    assert not any(x.startswith("Power") for x in lines)
    assert not any(x.startswith("Commute") for x in lines)
    assert any(x.startswith("Library") for x in lines)
    assert any(x.startswith("Birthday") for x in lines)
    assert lines[-1].startswith("No current data")


def test_sky_line_included_once_when_present() -> None:
    line = "Aurora chance tonight 21:00-23:30, clear skies, moon sets 20:40, you are free"
    text = render_brief_text(brief(sky=line))
    assert text.splitlines().count(line) == 1


def test_no_sky_line_when_null() -> None:
    assert render_brief_text(brief(sky=None)) == render_brief_text(brief())
    assert "tonight" not in render_brief_text(brief())


def test_sky_line_dropped_first_over_the_cap() -> None:
    result = brief(
        sky="Aurora chance tonight 21:00-23:30, clear skies, you are free",
        events=[BriefItem("09:00", "Standup")],
        weather=BriefWeather(8.4, 61),
        power=BriefPower("02:00", "04:00", True),
        commute=BriefCommute(25, "09:00"),
        birthdays=[BriefBirthday("Ann", 0)],
        library_due_soon=[BriefLoan("Dune", date(2026, 11, 25), 2)],
    )
    assert "Aurora" not in render_brief_text(result)


def test_quest_line_included_when_present() -> None:
    line = "Side quest: Wed 19:30 Kunsten late opening"
    assert render_brief_text(brief(quest=line)).splitlines()[-1] == line


def test_no_quest_line_when_null() -> None:
    assert render_brief_text(brief(quest=None)) == render_brief_text(brief())


def test_quest_dropped_after_sky_over_the_cap() -> None:
    result = brief(
        sky="Aurora chance tonight",
        quest="Side quest: Wed 19:30 Kunsten",
        events=[BriefItem("09:00", "Standup")],
        weather=BriefWeather(8.4, 61),
        power=BriefPower("02:00", "04:00", True),
        birthdays=[BriefBirthday("Ann", 0)],
    )
    text = render_brief_text(result)
    assert "Aurora" not in text
    assert "Side quest" in text


def _dossier(previous_days: int | None = None, birthday_after: int | None = None) -> Dossier:
    return Dossier(
        "e",
        previous=(
            PreviousSection(2, date(2026, 9, 1), previous_days, 90)
            if previous_days is not None
            else None
        ),
        birthday=(
            BirthdaySection(1, "Jonas", date(2026, 12, 10), birthday_after, 40)
            if birthday_after is not None
            else None
        ),
        weather=WeatherSection(5.0, 0.0, 10.0, None),
    )


def test_dossier_lines_zero_candidates() -> None:
    assert dossier_lines([]) == []
    assert dossier_lines([("Walk", Dossier("e", weather=WeatherSection(5.0, 0, 1, None)))]) == []


def test_dossier_lines_one_candidate() -> None:
    assert dossier_lines([("Dinner Jonas", _dossier(previous_days=63))]) == [
        "Dinner Jonas: last time 9 weeks ago"
    ]


def test_dossier_lines_three_candidates_cap_two_and_prefer_informative() -> None:
    lines = dossier_lines(
        [
            ("A", _dossier(previous_days=3)),
            ("B", _dossier(previous_days=20, birthday_after=9)),
            ("C", _dossier(birthday_after=0)),
        ]
    )
    assert lines == [
        "B: last time 2 weeks ago; Jonas's birthday in 9 days after",
        "C: Jonas's birthday on the day",
    ]


def test_dossier_lines_keep_time_order_on_ties() -> None:
    lines = dossier_lines([("A", _dossier(previous_days=3)), ("B", _dossier(previous_days=4))])
    assert [x.split(":")[0] for x in lines] == ["A", "B"]


def test_dossier_lines_rendered_in_text() -> None:
    text = render_brief_text(brief(dossier_lines=["Dinner Jonas: last time 9 weeks ago"]))
    assert "Tomorrow, Dinner Jonas: last time 9 weeks ago." in text.splitlines()


def test_no_dossier_lines_changes_nothing() -> None:
    assert render_brief_text(brief(dossier_lines=[])) == render_brief_text(brief())


def _horizon(days: int | None, empty: bool = False) -> Horizon:
    item = HorizonItem("Symfoniorkestret", TODAY, days, "calendar") if days is not None else None
    return Horizon(item, [item] if item else [], empty, 14)


def test_horizon_next_up_line() -> None:
    text = render_brief_text(brief(horizon=_horizon(10)))
    assert "Next up: Symfoniorkestret in 10 days." in text.splitlines()
    assert "Next up: Symfoniorkestret today." in render_brief_text(brief(horizon=_horizon(0)))


def test_horizon_empty_line() -> None:
    for h in (_horizon(None, True), _horizon(30, True)):
        assert "Nothing planned to look forward to." in render_brief_text(brief(horizon=h))


def test_horizon_no_data_has_no_line() -> None:
    assert render_brief_text(brief(horizon=None)) == render_brief_text(brief())


def test_fired_tripwires_get_a_watch_line() -> None:
    text = render_brief_text(brief(tripwires=["petrol cheap", "film listed"]))
    assert "You asked me to watch: petrol cheap; film listed." in text.splitlines()
    assert "You asked me to watch" not in render_brief_text(brief())


def test_errand_walk_clause_included_when_present() -> None:
    line = "Errand walk tomorrow 10:00-11:00 to Hovedbiblioteket: return Bog (4 km)."
    assert line in render_brief_text(brief(errand_walk=line)).splitlines()
    assert line in brief_heads_up(brief(errand_walk=line))


def test_no_errand_walk_clause_when_absent() -> None:
    assert render_brief_text(brief(errand_walk=None)) == render_brief_text(brief())


def test_unusual_clause_included_when_present() -> None:
    line = "Unusual for the season: Coldest 23 November since 2010."
    assert line in render_brief_text(brief(unusual=line)).splitlines()
    assert line in brief_heads_up(brief(unusual=line))


def test_no_unusual_clause_on_a_normal_day() -> None:
    assert render_brief_text(brief(unusual=None)) == render_brief_text(brief())
    assert "Unusual" not in "".join(brief_heads_up(brief()))


def test_library_event_line_included_when_present() -> None:
    line = "Thursday 17:00 free event Concert at Hovedbiblioteket, your reservation is ready there."
    assert line in render_brief_text(brief(library_event=line)).splitlines()
    assert line in brief_heads_up(brief(library_event=line))


def test_no_library_event_line_without_a_match() -> None:
    assert render_brief_text(brief(library_event=None)) == render_brief_text(brief())


def test_library_renew_lines_included_when_present() -> None:
    line = "Slow is behind your reading pace; renew it by Mon."
    assert line in render_brief_text(brief(library_renew=[line])).splitlines()
    assert line in brief_heads_up(brief(library_renew=[line]))
    assert render_brief_text(brief(library_renew=[])) == render_brief_text(brief())


SUNDAY_DAY = date(2026, 12, 13)
TOTAL = "3 things, about 25 minutes, would switch on X, Y and Z"


def test_unblock_line_only_on_sunday_and_when_not_empty() -> None:
    from homeserver.brief import unblock_line

    assert unblock_line(TOTAL, 3, SUNDAY_DAY) == f"Waiting on you: {TOTAL}."
    assert unblock_line(TOTAL, 3, date(2026, 12, 14)) is None  # Monday
    assert unblock_line(TOTAL, 3, date(2026, 12, 19)) is None  # Saturday
    assert unblock_line("Nothing is waiting on you.", 0, SUNDAY_DAY) is None


def test_brief_text_includes_the_unblock_line() -> None:
    text = render_brief_text(brief(unblock=f"Waiting on you: {TOTAL}."))
    assert f"Waiting on you: {TOTAL}." in text
    assert "Waiting on you" not in render_brief_text(brief())


def test_detour_clause_included_when_present() -> None:
    line = "Detour: Netto +3 min on the drive home, 4 errands in one stop."
    assert line in render_brief_text(brief(detour=line)).splitlines()
    assert line in brief_heads_up(brief(detour=line))


def test_no_detour_clause_when_absent() -> None:
    assert render_brief_text(brief(detour=None)) == render_brief_text(brief())
