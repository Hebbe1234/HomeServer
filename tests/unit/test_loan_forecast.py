from datetime import UTC, date, datetime, timedelta
from typing import Any

from homeserver.core.config import Settings
from homeserver.loan_forecast import (
    FinishedBook,
    forecast_loan,
    parse_dates_read,
    reading_pace,
)
from homeserver.queries import get_library
from homeserver.sources.base import Record
from tests.helpers import FixedClock

TODAY = date(2026, 11, 23)


def book(days: int, pages: int | None, finish: date = date(2026, 11, 1)) -> FinishedBook:
    return FinishedBook(finish - timedelta(days=days), finish, pages)


def test_pace_is_median_of_pages_per_day() -> None:
    books = [book(10, 100), book(10, 200), book(10, 500)]
    assert reading_pace(books) == 20.0


def test_pace_needs_three_usable_books() -> None:
    assert reading_pace([book(10, 100), book(10, 200)]) is None
    # a book without a page count does not count
    assert reading_pace([book(10, 100), book(10, 200), book(10, None)]) is None
    assert reading_pace([]) is None


def test_pace_uses_only_the_last_n_finished() -> None:
    old = [book(1, 1000, date(2026, 1, d)) for d in (1, 2, 3)]
    recent = [book(10, 100, date(2026, 10, d)) for d in (1, 2, 3)]
    assert reading_pace(old + recent, last_n=3) == 10.0


def test_same_day_book_counts_as_one_day() -> None:
    assert reading_pace([book(0, 30)] * 3) == 30.0


def test_forecast_behind_with_renew_by() -> None:
    f = forecast_loan(22.0, 200, True, date(2026, 11, 29), TODAY)
    assert f.verdict == "behind"
    assert f.finish_date == date(2026, 12, 3)  # ceil(200/22) = 10 days
    assert f.slack_days == -4
    assert f.renew_by == date(2026, 11, 29)
    assert f.progress_known is True


def test_forecast_slack_zero_is_on_pace() -> None:
    f = forecast_loan(20.0, 100, True, date(2026, 11, 28), TODAY)
    assert f.finish_date == date(2026, 11, 28)
    assert f.slack_days == 0
    assert f.verdict == "on_pace"
    assert f.renew_by is None


def test_forecast_one_day_late_is_behind() -> None:
    assert forecast_loan(20.0, 101, True, date(2026, 11, 28), TODAY).verdict == "behind"


def test_forecast_unknown_without_pace_or_pages() -> None:
    assert forecast_loan(None, 200, True, date(2026, 11, 29), TODAY).verdict == "unknown"
    f = forecast_loan(20.0, None, False, date(2026, 11, 29), TODAY)
    assert f.verdict == "unknown"
    assert f.finish_date is None


def test_forecast_says_when_progress_unknown() -> None:
    f = forecast_loan(20.0, 100, False, date(2026, 12, 29), TODAY)
    assert f.progress_known is False
    assert f.verdict == "on_pace"


def test_parse_dates_read() -> None:
    assert parse_dates_read("2026/10/02-2026/10/20") == (date(2026, 10, 2), date(2026, 10, 20))
    assert parse_dates_read("2026/10/02-2026/10/20, 2026/11/01-2026/11/09") == (
        date(2026, 11, 1),
        date(2026, 11, 9),
    )
    assert parse_dates_read("2026/10/02") is None
    assert parse_dates_read(None) is None


NOW = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)


class Repo:
    def __init__(self, loans: list[dict[str, Any]], books: list[dict[str, Any]]) -> None:
        self.loans, self.books = loans, books

    def latest_record(self, source: str, kind: str) -> Record | None:
        return Record("library", kind, "x", {"loans": self.loans, "reservations": []}, NOW)

    def list_records(self, source: str, kind: str) -> list[Record]:
        assert (source, kind) == ("storygraph", "book")
        return [Record(source, kind, str(i), b, NOW) for i, b in enumerate(self.books)]


def finished(i: int) -> dict[str, Any]:
    return {
        "title": f"Done {i}",
        "read_status": "read",
        "pages": 198,
        "dates_read": f"2026/09/{i:02d}-2026/09/{i + 9:02d}",
    }


def run(loans: list[dict[str, Any]], books: list[dict[str, Any]]):  # type: ignore[no-untyped-def]
    s = Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)
    return get_library(Repo(loans, books), s, FixedClock(NOW))  # type: ignore[arg-type]


def test_query_adds_forecast_from_storygraph_match() -> None:
    books = [finished(1), finished(2), finished(3)]
    books.append(
        {
            "title": "The Long Book",
            "read_status": "currently-reading",
            "pages": 400,
            "progress_pages": 200,
        }
    )
    loan = {"id": "1", "title": "the long book", "due": "2026-11-29"}
    result = run([loan], books)
    assert result is not None
    f = result.loans[0].loan_forecast
    assert f is not None
    assert f.verdict == "behind"  # pace 22/day, 200 left, due in 6 days
    assert f.renew_by == date(2026, 11, 29)


def test_query_unknown_with_few_finished_books() -> None:
    books = [finished(1), {"title": "X", "read_status": "currently-reading", "pages": 300}]
    result = run([{"id": "1", "title": "X", "due": "2026-11-29"}], books)
    assert result is not None
    assert result.loans[0].loan_forecast is not None
    assert result.loans[0].loan_forecast.verdict == "unknown"


def test_query_no_match_has_unknown_forecast() -> None:
    result = run([{"id": "1", "title": "Nothing", "due": "2026-11-29"}], [finished(1)] * 3)
    assert result is not None
    assert result.loans[0].loan_forecast is not None
    assert result.loans[0].loan_forecast.verdict == "unknown"


def test_query_without_storygraph_data_has_no_forecast() -> None:
    result = run([{"id": "1", "title": "A", "due": "2026-11-29"}], [])
    assert result is not None
    assert result.loans[0].loan_forecast is None
