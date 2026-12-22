from datetime import date

import pytest

from homeserver.lumps import detect, project
from homeserver.sources.ynab.client import Transaction, TransactionSplit

TODAY = date(2026, 2, 20)


def tx(
    d: str,
    amount: float,
    cat: str | None,
    *,
    deleted: bool = False,
    transfer: bool = False,
    splits: list[TransactionSplit] | None = None,
) -> Transaction:
    return Transaction(
        id=f"{d}-{cat}-{amount}",
        date=d,
        amount=amount,
        category_id=cat,
        category_name=cat,
        deleted=deleted,
        splits=splits or [],
        transfer=transfer,
    )


def fixture(insurance: float = 2400, tax: float = 3600) -> list[Transaction]:
    rows: list[Transaction] = []
    months = [(2024, m) for m in range(3, 13)] + [(2025, m) for m in range(1, 13)]
    months += [(2026, 1), (2026, 2)]
    for y, m in months:
        rows.append(tx(f"{y}-{m:02d}-01", -9500, "Rent"))
        rows.append(tx(f"{y}-{m:02d}-10", -45, "Fun"))
        rows.append(tx(f"{y}-{m:02d}-12", 30000, "Inflow"))
    rows.append(tx("2024-03-14", -insurance, "Insurance"))
    rows.append(tx("2025-03-16", -insurance * 1.05, "Insurance"))
    rows.append(tx("2024-08-20", -tax, "Car tax"))
    rows.append(tx("2025-08-22", -tax, "Car tax"))
    return rows


def test_finds_yearly_lumps_and_ignores_rent_and_small() -> None:
    lumps = detect(fixture(), TODAY, 500)
    assert sorted({lump.category for lump in lumps}) == ["Car tax", "Insurance"]


def test_projects_into_right_months() -> None:
    result = project(detect(fixture(), TODAY, 500), TODAY, months=6)
    assert not result.insufficient_history
    by = {m.month: m for m in result.months}
    assert list(by) == ["2026-03", "2026-04", "2026-05", "2026-06", "2026-07", "2026-08"]
    assert by["2026-03"].expected == pytest.approx(2520)
    assert by["2026-03"].top_categories == ["Insurance"]
    assert by["2026-08"].expected == pytest.approx(3600)
    assert by["2026-08"].top_categories == ["Car tax"]
    assert by["2026-04"].expected == 0
    assert by["2026-03"].low <= by["2026-03"].expected <= by["2026-03"].high


def test_set_aside_is_lumpiest_month_over_months_until() -> None:
    result = project(detect(fixture(), TODAY, 500), TODAY, months=6)
    assert result.set_aside_per_month == pytest.approx(3600 / 6)


def test_insufficient_history() -> None:
    rows = [t for t in fixture() if t.date >= "2025-05-01"]
    result = project(detect(rows, TODAY, 500), TODAY)
    assert result.insufficient_history
    assert result.months == []
    assert result.set_aside_per_month == 0


def test_skips_deleted_transfers_and_inflows() -> None:
    rows = [
        *fixture(),
        tx("2025-05-05", -9000, "Boat", deleted=True),
        tx("2025-05-06", -9000, "Boat2", transfer=True),
        tx("2025-05-07", 9000, "Refund"),
        tx("2025-05-08", -9000, "Credit Card Payments"),
    ]
    assert sorted({lump.category for lump in detect(rows, TODAY, 500)}) == [
        "Car tax",
        "Insurance",
    ]


def test_regular_category_dropped() -> None:
    rows = [*fixture(), *(tx(f"2025-{m:02d}-05", -700, "Groceries") for m in range(3, 13))]
    rows += [tx("2026-01-05", -700, "Groceries"), tx("2026-02-05", -700, "Groceries")]
    assert "Groceries" not in {lump.category for lump in detect(rows, TODAY, 500)}


def test_one_off_without_yearly_match_is_not_projected_expected() -> None:
    rows = [*fixture(), tx("2025-06-10", -5000, "Dentist")]
    result = project(detect(rows, TODAY, 500), TODAY)
    june = next(m for m in result.months if m.month == "2026-06")
    assert june.expected == 0
    assert june.high >= 5000


def test_split_uses_split_categories() -> None:
    split = [TransactionSplit(-4000, "a", "Holiday"), TransactionSplit(-100, "b", "Fun")]
    rows = [*fixture(), tx("2025-06-10", -4100, None, splits=split)]
    assert "Holiday" in {lump.category for lump in detect(rows, TODAY, 500)}


def _result(expected: list[float], cats: list[list[tuple[str, bool]]] | None = None) -> object:
    from homeserver.lumps import LumpCategory, LumpMonth, LumpsResult

    months = []
    for i, e in enumerate(expected):
        names = (cats or [[("Insurance", True)] if e else [] for _ in expected])[i]
        months.append(
            LumpMonth(
                f"2027-{i + 1:02d}",
                e * 0.75,
                e * 1.25,
                e,
                [LumpCategory(c, e, [date(2026, i + 1, 5)], y) for c, y in names],
            )
        )
    return LumpsResult("ok", None, months, 600.0, "x")


def test_review_line_names_the_lumpy_month_and_the_set_aside() -> None:
    from homeserver.lumps import review_line

    result = _result(
        [0, 0, 2520, 0, 3600, 0],
        [[], [], [("Insurance", True)], [], [("Car tax", True), ("Maybe", False)], []],
    )
    assert review_line(result) == (  # type: ignore[arg-type]
        "Næste store udgiftsmåned: maj ca. 3 600 kr (Car tax); læg ca. 600 kr/md til side"
    )


def test_review_line_is_none_for_a_flat_or_unusable_projection() -> None:
    from homeserver.lumps import LumpsResult, review_line

    assert review_line(_result([1000, 1000, 1100, 900, 1000, 1000])) is None  # type: ignore[arg-type]
    assert review_line(_result([0, 0, 0, 0, 0, 0])) is None  # type: ignore[arg-type]
    assert review_line(LumpsResult("insufficient_history", "r", [], 0.0, "s")) is None
    assert review_line(LumpsResult("no_data", "r", [], 0.0, "s")) is None
