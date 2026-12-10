from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo

from homeserver.price_tags import Spend, parse_categories
from homeserver.week_plans import WeekPlans, category_balances, plans_line, week_of_plans

TZ = ZoneInfo("Europe/Copenhagen")
TODAY = date(2026, 12, 10)
CATS = parse_categories("Eating out, Fun")


@dataclass(frozen=True)
class Ev:
    id: str
    summary: str
    start: str
    end: str
    all_day: bool = False


def ev(id: str, day: str, title: str = "Dinner out") -> Ev:
    return Ev(id, title, f"{day}T18:00:00+01:00", f"{day}T21:00:00+01:00")


PAST = [ev("a", "2026-09-05"), ev("b", "2026-10-03"), ev("c", "2026-11-07")]
SPEND = [
    Spend(date(2026, 9, 5), -200.0, "Eating out"),
    Spend(date(2026, 10, 3), -300.0, "Eating out"),
    Spend(date(2026, 11, 8), -480.0, "Eating out"),
]
BALANCES = {"Eating out": 600.0}


def plans(upcoming: list[Ev], balances: dict[str, float] | None = None) -> WeekPlans | None:
    return week_of_plans(
        upcoming, [*PAST, *upcoming], SPEND, CATS, BALANCES if balances is None else balances,
        TODAY, tz=TZ,
    )  # fmt: skip


def test_sums_the_tags_of_the_coming_weeks_events() -> None:
    result = plans([ev("n1", "2026-12-12"), ev("n2", "2026-12-15", "dinner out")])

    assert result == WeekPlans(planned=600.0, tagged=2, names=("Eating out",), left=600.0)


def test_events_beyond_the_week_or_without_a_tag_do_not_count() -> None:
    result = plans(
        [ev("n1", "2026-12-12"), ev("far", "2026-12-17"), ev("x", "2026-12-11", "Dentist")]
    )

    assert result is not None and result.planned == 300.0 and result.tagged == 1


def test_silent_when_no_event_has_a_tag() -> None:
    assert plans([ev("x", "2026-12-11", "Dentist")]) is None
    assert plans([]) is None


def test_left_is_none_without_category_records() -> None:
    result = plans([ev("n1", "2026-12-12")], balances={})

    assert result is not None and result.left is None and result.names == ()


def test_line_matches_the_example_wording() -> None:
    line = plans_line(WeekPlans(1100.0, 3, ("Eating out",), 600.0))
    assert line == "Plans ~1 100 kr, Eating out has 600 left"
    assert plans_line(WeekPlans(340.0, 1, ("Eating out", "Fun"), 1250.4)) == (
        "Plans ~340 kr, discretionary categories have 1 250 left"
    )
    assert plans_line(WeekPlans(340.0, 1, ("Fun",), -50.0)) == "Plans ~340 kr, Fun is 50 over"
    assert plans_line(WeekPlans(340.0, 1, (), None)) == "Plans ~340 kr"


def test_category_balances_use_the_latest_month_and_only_discretionary_names() -> None:
    rows = [
        {"month": "2026-11-01", "name": "Eating out", "balance": 100.0},
        {"month": "2026-12-01", "name": "Eating out", "balance": 600.0},
        {"month": "2026-12-01", "name": "fun", "balance": 50.0},
        {"month": "2026-12-01", "name": "Rent", "balance": 9999.0},
    ]
    assert category_balances(rows, CATS) == {"Eating out": 600.0, "fun": 50.0}
    assert category_balances([], CATS) == {}
