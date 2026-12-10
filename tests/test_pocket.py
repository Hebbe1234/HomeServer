from datetime import date, datetime

import pytest

from homeserver.pocket import (
    BirthdayToday,
    BookDue,
    ErrandTask,
    ForecastHour,
    PocketItem,
    pocket_items,
)

NOW = datetime(2026, 12, 10, 12, 0)
BACK = datetime(2026, 12, 10, 17, 30)


def fh(hour: int, prob=None, mm=None, temp=None) -> ForecastHour:
    return ForecastHour(datetime(2026, 12, 10, hour), prob, mm, temp)


def run(**kw):
    args = {
        "now": NOW,
        "return_time": BACK,
        "books_due": [],
        "forecast": [],
        "birthdays_today": [],
        "errand_tasks": [],
        "always": [],
    }
    args.update(kw)
    return pocket_items(**args)


def test_empty():
    assert run() == []


@pytest.mark.parametrize(
    ("due", "expected"),
    [
        (date(2026, 12, 12), "due in 2 days"),
        (date(2026, 12, 11), "due in 1 day"),
        (date(2026, 12, 10), "due today"),
        (date(2026, 12, 8), "overdue by 2 days"),
        (date(2026, 12, 13), "due in 3 days"),
        (date(2026, 12, 14), None),
    ],
)
def test_return(due, expected):
    items = run(books_due=[BookDue("Dune", due)])
    if expected is None:
        assert items == []
    else:
        assert items == [PocketItem("return", "Return Dune", expected)]


@pytest.mark.parametrize(
    ("hour", "texts"),
    [
        (fh(17, prob=40), ["Umbrella"]),
        (fh(17, prob=39), []),
        (fh(17, prob=0, mm=0.2), ["Umbrella"]),
        (fh(17, mm=0.1), []),
        (fh(17, temp=11.9), ["Jacket"]),
        (fh(17, temp=12), []),
        (fh(17, prob=80, temp=5), ["Umbrella", "Jacket"]),
        (fh(18, prob=90, temp=0), []),  # not the return hour
    ],
)
def test_weather(hour, texts):
    items = run(forecast=[fh(12, prob=0, mm=0, temp=20), hour])
    assert [i.text for i in items] == texts
    assert all(i.kind == "weather" for i in items)


def test_rain_later_but_dry_now_gives_umbrella():
    items = run(forecast=[fh(12, prob=0, mm=0, temp=15), fh(17, prob=70, temp=15)])
    assert [i.text for i in items] == ["Umbrella"]


def test_no_return_time_no_weather():
    assert run(return_time=None, forecast=[fh(17, prob=90)]) == []


def test_gift_needs_idea():
    items = run(birthdays_today=[BirthdayToday("Ann", "Wine"), BirthdayToday("Bo", None)])
    assert items == [PocketItem("gift", "Wine", "Ann has a birthday today")]


def test_order_is_stable():
    items = run(
        books_due=[BookDue("Dune", date(2026, 12, 12))],
        forecast=[fh(17, prob=90)],
        birthdays_today=[BirthdayToday("Ann", "Wine")],
        errand_tasks=[ErrandTask("Post parcel")],
        always=["Keys"],
    )
    assert [i.kind for i in items] == ["return", "weather", "gift", "errand", "always"]
