import pytest

from homeserver.inflation import (
    CategoryInput,
    PersonalInflation,
    inflation_sentence,
    month_back,
    personal_inflation,
    series_growth,
)

PERIODS = [month_back("2026-10", n) for n in range(12, -1, -1)]  # 2025-10 .. 2026-10


def ramp(total: float) -> dict[str, float]:
    """Index series growing by the same ratio every month, `total` over the 12 months."""
    ratio = (1 + total) ** (1 / 12)
    return {p: 100 * ratio**i for i, p in enumerate(PERIODS)}


def inputs(**changes: tuple[float, float, float]) -> list[CategoryInput]:
    """name -> (12-month spend, allowance a year ago, allowance now)."""
    return [CategoryInput(n, s, a0, a1) for n, (s, a0, a1) in changes.items()]


SERIES = {"Food": ramp(0.061), "Transport": ramp(0.018), "Leisure": ramp(0.015)}
CATS = inputs(Food=(40000, 3000, 3000), Transport=(30000, 2500, 2800), Leisure=(30000, 2000, 2000))


def test_month_back() -> None:
    assert month_back("2026-01", 1) == "2025-12"
    assert month_back("2026-10", 12) == "2025-10"


def test_series_growth_chains_monthly_links() -> None:
    # a one-month spike must not be lost: the chain of links equals last / first
    s = {"2026-01": 100.0, "2026-02": 100.0, "2026-03": 110.0}
    assert series_growth(s, "2026-03", 2) == pytest.approx(0.10)
    assert series_growth(s, "2026-03", 3) is None  # no data before the chain starts


def test_personal_vs_headline_with_largest_contributor() -> None:
    r = personal_inflation(CATS, SERIES, ramp(0.019), "2026-10")
    assert r.state == "ok"
    assert r.period == "2026-10"
    assert r.personal_pct == 3.4
    assert r.headline_pct == 1.9
    assert r.largest_contributor == "Food"
    assert "3.4%" in r.summary and "1.9%" in r.summary and "Food" in r.summary


def test_weights_sum_to_one_and_contributions_sum_to_personal() -> None:
    r = personal_inflation(CATS, SERIES, ramp(0.019), "2026-10")
    assert sum(c.weight for c in r.categories) == pytest.approx(1.0, abs=1e-3)
    assert [c.weight for c in r.categories] == [0.4, 0.3, 0.3]
    total = sum(c.contribution_pct for c in r.categories)
    assert total == pytest.approx(r.personal_pct, abs=0.06)


def test_behind_allowance_flag() -> None:
    r = personal_inflation(CATS, SERIES, ramp(0.019), "2026-10")
    by = {c.name: c for c in r.categories}
    assert by["Food"].behind_allowance is True  # prices +6.1%, allowance flat
    assert by["Transport"].behind_allowance is False  # allowance +12%, prices +1.2%
    assert by["Food"].allowance_change_pct == 0.0
    assert by["Transport"].allowance_change_pct == 12.0


def test_no_allowance_history_leaves_flag_unknown() -> None:
    cats = inputs(Food=(40000, None, 3000))  # type: ignore[arg-type]
    r = personal_inflation(cats, SERIES, None, "2026-10")
    assert r.categories[0].behind_allowance is None
    assert r.headline_pct is None


def test_category_without_index_or_spend_is_reported_missing() -> None:
    cats = CATS + inputs(Rent=(50000, 1, 1), Free=(0, 1, 1))
    series = {**SERIES, "Free": ramp(0.01)}
    r = personal_inflation(cats, series, ramp(0.019), "2026-10")
    assert r.missing == ["Rent"]  # no index; zero spend is simply not weighted
    assert [c.name for c in r.categories] == ["Food", "Transport", "Leisure"]
    assert sum(c.weight for c in r.categories) == pytest.approx(1.0, abs=1e-3)


def test_gaps_in_the_chain_count_as_missing() -> None:
    series = {**SERIES, "Food": {k: v for k, v in SERIES["Food"].items() if k != "2026-03"}}
    r = personal_inflation(CATS, series, ramp(0.019), "2026-10")
    assert r.missing == ["Food"]
    assert {c.name for c in r.categories} == {"Transport", "Leisure"}


def test_nothing_usable_is_a_clear_empty_state() -> None:
    r = personal_inflation([], SERIES, None, "2026-10")
    assert r.state == "no_data" and r.personal_pct is None and r.summary
    r = personal_inflation(CATS, {}, None, None)
    assert r.state == "no_data" and r.categories == []


def _result() -> PersonalInflation:
    return personal_inflation(CATS, SERIES, ramp(0.04), "2026-10")


def test_review_line_names_personal_headline_and_driver() -> None:
    line = inflation_sentence(_result())
    assert line is not None
    assert line.startswith("Your prices rose ")
    assert "the headline says 4.0%" in line
    assert "Food +6.1% is why." in line


def test_review_line_lists_categories_behind_allowance() -> None:
    line = inflation_sentence(_result())
    assert line is not None
    assert line.endswith("Behind your allowance: Food, Leisure.")


def test_review_line_without_headline_and_without_data() -> None:
    no_head = inflation_sentence(personal_inflation(CATS, SERIES, None, "2026-10"))
    assert no_head is not None and "headline" not in no_head
    assert inflation_sentence(personal_inflation([], {}, None, None)) is None
