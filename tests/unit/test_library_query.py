from datetime import UTC, date, datetime, timedelta
from typing import Any

from homeserver.core.config import Settings
from homeserver.queries import get_library
from homeserver.sources.base import Record
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)


class StubRepo:
    def __init__(self, record: Record | None, books: list[dict[str, Any]] | None = None) -> None:
        self._record = record
        self._books = books or []

    def latest_record(self, source: str, kind: str) -> Record | None:
        assert (source, kind) == ("library", "library_snapshot")
        return self._record

    def list_records(self, source: str, kind: str) -> list[Record]:
        return [Record("storygraph", "book", str(i), b, NOW) for i, b in enumerate(self._books)]


def settings() -> Settings:
    return Settings(database_url="postgresql://x", home_lat=1.0, home_lon=2.0)


def record(
    loans: list[dict[str, Any]] | None = None,
    reservations: list[dict[str, Any]] | None = None,
    observed_at: datetime = NOW,
) -> Record:
    payload = {"loans": loans or [], "reservations": reservations or []}
    return Record("library", "library_snapshot", "x", payload, observed_at)


def loan(id: str, title: str, due: str) -> dict[str, Any]:
    return {"id": id, "title": title, "due": due}


def reservation(id: str, state: str) -> dict[str, Any]:
    return {"id": id, "title": id, "state": state, "pickup_by": None}


def run(rec: Record | None, now: datetime = NOW):  # type: ignore[no-untyped-def]
    return get_library(StubRepo(rec), settings(), FixedClock(now))  # type: ignore[arg-type]


def test_none_when_never_fetched() -> None:
    assert run(None) is None


def test_due_today_is_not_overdue() -> None:
    result = run(record(loans=[loan("1", "A", "2026-11-23")]))
    assert result is not None
    assert result.loans[0].overdue is False
    assert result.overdue_count == 0


def test_due_yesterday_is_overdue_and_counted() -> None:
    result = run(record(loans=[loan("1", "A", "2026-11-22")]))
    assert result is not None
    assert result.loans[0].overdue is True
    assert result.overdue_count == 1


def test_overdue_uses_local_date_not_utc() -> None:
    now = datetime(2026, 11, 22, 23, 30, tzinfo=UTC)  # 00:30 on the 23rd in Copenhagen
    result = run(
        record(loans=[loan("1", "A", "2026-11-22"), loan("2", "B", "2026-11-23")], observed_at=now),
        now,
    )
    assert result is not None
    assert [(x.id, x.overdue) for x in result.loans] == [("1", True), ("2", False)]


def test_loans_sorted_by_due_then_title() -> None:
    result = run(
        record(
            loans=[
                loan("1", "B", "2026-12-01"),
                loan("2", "Z", "2026-11-30"),
                loan("3", "A", "2026-12-01"),
            ]
        )
    )
    assert result is not None
    assert [x.id for x in result.loans] == ["2", "3", "1"]
    assert result.next_due == date(2026, 11, 30)


def test_next_due_none_without_loans() -> None:
    result = run(record())
    assert result is not None
    assert result.next_due is None


def test_ready_vs_total_reservations() -> None:
    result = run(
        record(
            reservations=[
                reservation("a", "ready"),
                reservation("b", "ready"),
                reservation("c", "waiting"),
                reservation("d", "in_transit"),
            ]
        )
    )
    assert result is not None
    assert result.ready_count == 2
    assert result.reservations_total == 4


def test_empty_snapshot_returns_zero_counts() -> None:
    result = run(record())
    assert result is not None
    assert (result.overdue_count, result.ready_count, result.reservations_total) == (0, 0, 0)
    assert result.loans == [] and result.reservations == []
    assert result.stale is False


def test_stale_after_max_age_but_data_kept() -> None:
    observed = NOW - timedelta(minutes=settings().library_max_age_minutes + 1)
    result = run(record(loans=[loan("1", "A", "2026-12-01")], observed_at=observed))
    assert result is not None
    assert result.stale is True
    assert len(result.loans) == 1
    assert result.as_of == observed


def test_details_pass_through_and_old_payloads_give_none() -> None:
    result = run(
        record(
            loans=[
                {
                    **loan("1", "A", "2026-11-25"),
                    "loan_date": "2026-11-01",
                    "renewable": False,
                    "renewal_reasons": ["deniedReserved"],
                    "loan_type": "interlibrary",
                    "author": "Au",
                },
                loan("2", "B", "2026-11-30"),
            ],
            reservations=[
                {
                    **reservation("r", "waiting"),
                    "number_in_queue": 3,
                    "pickup_branch": "FAKE",
                    "reserved_on": "2026-11-12",
                },
                reservation("s", "ready"),
            ],
        )
    )
    assert result is not None
    a, b = result.loans
    assert (a.loan_date, a.renewable, a.renewal_reasons, a.loan_type, a.author) == (
        date(2026, 11, 1),
        False,
        ["deniedReserved"],
        "interlibrary",
        "Au",
    )
    assert (b.loan_date, b.renewable, b.renewal_reasons, b.loan_type, b.author) == (None,) * 5
    r, s = result.reservations
    assert (r.number_in_queue, r.pickup_branch, r.reserved_on) == (3, "FAKE", date(2026, 11, 12))
    assert (s.number_in_queue, s.pickup_branch, s.reserved_on) == (None, None, None)
    assert result.loans_total == 2


def sg(title: str, status: str = "currently-reading") -> dict[str, Any]:
    return {"title": title, "read_status": status}


def missing(loans: list[dict[str, Any]], books: list[dict[str, Any]] | None) -> list[bool | None]:
    result = get_library(
        StubRepo(record(loans=loans), books),
        settings(),
        FixedClock(NOW),  # type: ignore[arg-type]
    )
    assert result is not None
    return [x.missing_on_storygraph for x in result.loans]


def recent(title: str, days_ago: int = 2) -> dict[str, Any]:
    borrowed = (NOW.date() - timedelta(days=days_ago)).isoformat()
    return {**loan(title, title, "2026-12-10"), "loan_date": borrowed}


def test_recent_loan_missing_from_storygraph_is_flagged() -> None:
    assert missing([recent("Dune")], [sg("Piranesi")]) == [True]


def test_loan_on_any_shelf_is_not_flagged() -> None:
    assert missing([recent("Dune")], [sg("Dune", "read")]) == [False]
    assert missing([recent("Dune")], [sg("Dune")]) == [False]


def test_match_ignores_case_punctuation_and_subtitle() -> None:
    assert missing([recent("The Hobbit")], [sg("the hobbit!")]) == [False]
    assert missing([recent("Piranesi")], [sg("Piranesi: A Novel")]) == [False]


def test_one_word_title_does_not_match_a_longer_title() -> None:
    assert missing([recent("Dune")], [sg("Dune Messiah")]) == [True]


def test_no_storygraph_data_means_unknown() -> None:
    assert missing([recent("Dune")], None) == [None]


def test_old_or_undated_loans_are_not_flagged() -> None:
    old = recent("Dune", days_ago=30)
    undated = loan("2", "Emma", "2026-12-10")
    assert missing([old, undated], [sg("Piranesi")]) == [False, False]
