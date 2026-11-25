from datetime import date

import pytest

from homeserver.brief import render_brief_text
from homeserver.queries import BriefItem, BriefLoan, BriefResult, BriefWeather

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
