from datetime import date

from homeserver.sources.ynab.client import Transaction
from homeserver.subscriptions import detect_subscriptions

TODAY = date(2026, 11, 25)


def tx(
    when: str,
    amount: float,
    payee: str | None = "Netflix",
    *,
    deleted: bool = False,
    transfer: bool = False,
) -> Transaction:
    return Transaction(
        f"{payee}-{when}-{amount}", when, amount, None, None, deleted, [], payee, transfer
    )


def monthly(payee: str, amount: float, months: list[tuple[int, int]], day: int = 5):
    return [tx(f"{y}-{m:02d}-{day:02d}", amount, payee) for y, m in months]


def test_netflix_price_change_is_found_on_the_right_date() -> None:
    rows = monthly("Netflix", -129.0, [(2026, m) for m in range(5, 10)]) + monthly(
        "Netflix", -149.0, [(2026, 10), (2026, 11)]
    )
    [sub] = detect_subscriptions(rows, TODAY)
    assert (sub.payee, sub.cadence) == ("Netflix", "monthly")
    assert sub.amount == 149.0
    assert sub.last_charge == date(2026, 11, 5)
    assert sub.next_charge == date(2026, 12, 5)
    assert [(p.since, p.amount) for p in sub.price_history] == [
        (date(2026, 5, 5), 129.0),
        (date(2026, 10, 5), 149.0),
    ]
    assert sub.price_history[1].previous == 129.0
    assert sub.price_history[0].previous is None


def test_steady_price_has_a_single_history_entry() -> None:
    rows = monthly("Spotify", -99.0, [(2026, 9), (2026, 10), (2026, 11)])
    [sub] = detect_subscriptions(rows, TODAY)
    assert len(sub.price_history) == 1


def test_jittery_dates_across_short_and_long_months_still_monthly() -> None:
    days = ["2026-08-31", "2026-09-30", "2026-10-31", "2026-11-30"]
    rows = [tx(d, -79.0, "Cloud") for d in days]
    [sub] = detect_subscriptions(rows, date(2026, 12, 2))
    assert sub.cadence == "monthly"
    assert sub.next_charge == date(2026, 12, 30)


def test_yearly_with_two_occurrences_is_detected() -> None:
    rows = [tx("2025-03-10", -600.0, "Domain"), tx("2026-03-10", -600.0, "Domain")]
    [sub] = detect_subscriptions(rows, TODAY)
    assert sub.cadence == "yearly"
    assert sub.next_charge == date(2027, 3, 10)


def test_two_monthly_occurrences_are_too_few() -> None:
    rows = monthly("Gym", -300.0, [(2026, 10), (2026, 11)])
    assert detect_subscriptions(rows, TODAY) == []


def test_irregular_shop_purchases_are_not_detected() -> None:
    dates = ["2026-08-03", "2026-08-19", "2026-09-07", "2026-10-30", "2026-11-02"]
    rows = [tx(d, -150.0, "Shop") for d in dates]
    assert detect_subscriptions(rows, TODAY) == []


def test_one_off_charge_is_not_detected() -> None:
    assert detect_subscriptions([tx("2026-11-01", -999.0, "TV store")], TODAY) == []


def test_near_miss_amounts_are_not_a_subscription() -> None:
    amounts = [-100.0, -130.0, -80.0, -150.0]
    rows = [tx(f"2026-{m:02d}-05", a, "Power") for m, a in zip(range(8, 12), amounts, strict=True)]
    assert detect_subscriptions(rows, TODAY) == []


def test_refunds_transfers_deleted_and_payeeless_are_ignored() -> None:
    months = [(2026, m) for m in (8, 9, 10, 11)]
    inflow = [tx(f"{y}-{m:02d}-05", 129.0, "Netflix") for y, m in months]
    transfers = [tx(f"{y}-{m:02d}-05", -129.0, "Savings", transfer=True) for y, m in months]
    deleted = [tx(f"{y}-{m:02d}-05", -129.0, "Gone", deleted=True) for y, m in months]
    nameless = [tx(f"{y}-{m:02d}-05", -129.0, None) for y, m in months]
    assert detect_subscriptions(inflow + transfers + deleted + nameless, TODAY) == []


def test_refund_among_charges_does_not_break_the_series() -> None:
    rows = monthly("Netflix", -129.0, [(2026, m) for m in (8, 9, 10, 11)])
    rows.append(tx("2026-10-20", 129.0, "Netflix"))
    [sub] = detect_subscriptions(rows, TODAY)
    assert sub.last_charge == date(2026, 11, 5)


def test_payee_match_ignores_case_and_spaces() -> None:
    rows = [
        tx("2026-09-05", -99.0, "SPOTIFY"),
        tx("2026-10-05", -99.0, " spotify "),
        tx("2026-11-05", -99.0, "Spotify"),
    ]
    assert len(detect_subscriptions(rows, TODAY)) == 1


def test_lapsed_subscription_is_dropped() -> None:
    rows = monthly("Old", -50.0, [(2026, 1), (2026, 2), (2026, 3), (2026, 4)])
    assert detect_subscriptions(rows, TODAY) == []


def test_old_irregular_history_before_the_series_is_ignored() -> None:
    rows = [tx("2026-01-02", -129.0, "Netflix"), tx("2026-03-17", -129.0, "Netflix")]
    rows += monthly("Netflix", -129.0, [(2026, 8), (2026, 9), (2026, 10), (2026, 11)])
    [sub] = detect_subscriptions(rows, TODAY)
    assert sub.price_history[0].since == date(2026, 8, 5)


def test_result_is_sorted_by_next_charge() -> None:
    rows = monthly("B", -10.0, [(2026, 9), (2026, 10), (2026, 11)], day=20)
    rows += monthly("A", -10.0, [(2026, 9), (2026, 10), (2026, 11)], day=3)
    assert [s.payee for s in detect_subscriptions(rows, TODAY)] == ["A", "B"]
