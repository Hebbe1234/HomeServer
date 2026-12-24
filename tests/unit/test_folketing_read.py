from datetime import UTC, date, datetime

import pytest

from homeserver.folketing import WatchedBill, review_line, watched_bills
from homeserver.sources.base import Record


def wb(title: str, status: str, next_vote: date | None, day: int = 20) -> WatchedBill:
    return WatchedBill(
        id=day,
        number=f"L {day}",
        title=title,
        status=status,
        next_vote=next_vote,
        matched_topics=["elafgift"],
        changed_at=datetime(2026, 12, day, tzinfo=UTC),
        history=[],
    )


def test_no_changed_bills_gives_no_line() -> None:
    assert review_line([]) is None


def test_one_changed_bill_names_it_with_next_vote() -> None:
    line = review_line([wb("Lov om elafgift", "Fremsat", date(2026, 12, 30))])
    expected = (
        "Folketinget: 1 sag rører dine emner, Lov om elafgift er i Fremsat, "
        "næste afstemning 2026-12-30"
    )
    assert line == expected


def test_bill_without_next_vote_leaves_the_clause_out() -> None:
    assert review_line([wb("Lov om elafgift", "Fremsat", None)]) == (
        "Folketinget: 1 sag rører dine emner, Lov om elafgift er i Fremsat"
    )


def test_three_changed_bills_name_two_and_count_the_rest() -> None:
    bills = [
        wb("A", "Fremsat", date(2026, 12, 30), 22),
        wb("B", "Anmeldt", None, 21),
        wb("C", "Fremsat", None, 20),
    ]
    assert review_line(bills) == (
        "Folketinget: 3 sager rører dine emner, A er i Fremsat, næste afstemning 2026-12-30; "
        "B er i Anmeldt (+1 flere)"
    )


@pytest.mark.parametrize("n", [1, 2])
def test_no_plus_more_up_to_two(n: int) -> None:
    line = review_line([wb(str(i), "x", None, 20 + i) for i in range(n)])
    assert line is not None and "flere" not in line


def rec(kind: str, ext: str, payload: dict[str, object], day: int) -> Record:
    return Record("folketing", kind, ext, payload, datetime(2026, 12, day, tzinfo=UTC))


def test_watched_bills_newest_change_first_with_history() -> None:
    old = {
        "id": 1,
        "title": "Old",
        "number": "L 1",
        "status": "Anmeldt",
        "status_id": 11,
        "next_vote": None,
        "matched_topics": ["bil"],
        "changed_at": "2026-12-10T00:00:00+00:00",
    }
    new = {
        **old,
        "id": 2,
        "title": "New",
        "next_vote": "2026-12-30",
        "changed_at": "2026-12-20T00:00:00+00:00",
    }
    stored = [
        rec("bill", "1", old, 10),
        rec("bill", "2", new, 20),
        rec("stage_change", "2:a", {**new, "status": "Anmeldt"}, 18),
        rec("stage_change", "2:b", new, 20),
        rec("cursor", "poll", {"since": "x"}, 21),
    ]
    from homeserver.store.repo import Repository  # noqa: F401  (typing only)

    class Repo:
        def list_records(
            self, source: str, kind: str, since: datetime | None = None
        ) -> list[Record]:
            return [r for r in stored if r.kind == kind]

    bills = watched_bills(Repo())  # type: ignore[arg-type]
    assert [b.title for b in bills] == ["New", "Old"]
    assert bills[0].next_vote == date(2026, 12, 30)
    assert [h.status for h in bills[0].history] == ["Anmeldt", "Anmeldt"]
    assert [h.changed_at.day for h in bills[0].history] == [20, 18]  # newest first
    assert bills[1].history == []
