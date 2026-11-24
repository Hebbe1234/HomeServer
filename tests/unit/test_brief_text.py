from datetime import date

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
            BriefItem("09:00", "Standup"),
            BriefItem("13:00", "Lunch"),
        ],
        tasks_due=[BriefItem("15:00", "Call bank"), BriefItem(None, "Buy milk")],
    )

    assert render_brief_text(result) == (
        "Today: 3 events, 2 tasks.\n8 C, light rain.\nFirst event 09:00 Standup.\nAll day: Holiday."
    )


def test_empty_day() -> None:
    assert render_brief_text(brief()) == "Today: nothing planned."


def test_empty_day_with_weather() -> None:
    assert render_brief_text(brief(weather=BriefWeather(-1.6, 71))) == (
        "Today: nothing planned.\n-2 C, light snow."
    )


def test_overdue_tasks() -> None:
    result = brief(tasks_due=[BriefItem(None, "A")], tasks_overdue_count=2)

    assert render_brief_text(result) == "Today: 0 events, 1 task, 2 overdue."


def test_library_due_soon() -> None:
    result = brief(
        library_due_soon=[
            BriefLoan("A", date(2026, 11, 25), 2),
            BriefLoan("B", date(2026, 11, 23), 0),
            BriefLoan("C", date(2026, 11, 20), -3),
        ]
    )

    assert render_brief_text(result) == (
        "Today: nothing planned.\nLibrary: 3 loans, 1 overdue, 1 due today, next due in 2 days."
    )


def test_single_loan_due_in_two_days() -> None:
    result = brief(library_due_soon=[BriefLoan("A", date(2026, 11, 25), 2)])

    assert render_brief_text(result) == ("Today: nothing planned.\nLibrary: 1 loan due in 2 days.")


def test_missing_sources() -> None:
    result = brief(sections_missing=["todoist", "gcal"])

    assert render_brief_text(result) == (
        "Today: nothing planned.\nNo current data from: todoist, gcal."
    )


def test_unknown_weather_code() -> None:
    assert "12 C, unknown conditions." in render_brief_text(brief(weather=BriefWeather(12.0, 1234)))
