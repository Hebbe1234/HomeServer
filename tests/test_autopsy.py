from datetime import date
from pathlib import Path

import pytest

from homeserver import autopsy

SEED = Path(__file__).resolve().parent.parent / "docs" / "feature-keys.yaml"


def test_seed_file_loads() -> None:
    epics = autopsy.load_feature_keys(SEED.read_text())
    assert len(epics) >= 9
    assert epics[0].keys and epics[0].closed == date(2026, 12, 23)


def test_seed_file_has_the_parcels_epic() -> None:
    epics = {e.epic: e for e in autopsy.load_feature_keys(SEED.read_text())}
    assert [(k.kind, k.name) for k in epics[23].keys] == [("card", "parcels")]


def test_rejects_unknown_kind() -> None:
    text = "epics:\n  - {epic: 1, title: t, closed: 2026-01-01, keys: [{kind: page, name: x}]}\n"
    with pytest.raises(ValueError, match="kind"):
        autopsy.load_feature_keys(text)


def test_rejects_duplicate_epic() -> None:
    one = "  - {epic: 1, title: t, closed: 2026-01-01, keys: [{kind: card, name: x}]}\n"
    with pytest.raises(ValueError, match="duplicate"):
        autopsy.load_feature_keys("epics:\n" + one + one)


def test_rejects_missing_field_and_empty_keys() -> None:
    with pytest.raises(ValueError):
        autopsy.load_feature_keys("epics:\n  - {epic: 1, title: t, closed: 2026-01-01}\n")
    with pytest.raises(ValueError):
        autopsy.load_feature_keys("epics:\n  - {epic: 1, title: t, closed: 2026-01-01, keys: []}\n")


@pytest.mark.parametrize(
    ("views", "uses", "expected"),
    [(20, 3, "keep"), (19, 3, "unused"), (20, 2, "unused"), (0, 0, "unused")],
)
def test_card_thresholds(views: int, uses: int, expected: str) -> None:
    assert autopsy.verdict("card", uses, views).label == expected


@pytest.mark.parametrize(("calls", "expected"), [(3, "keep"), (2, "unused"), (0, "unused")])
def test_tool_thresholds(calls: int, expected: str) -> None:
    assert autopsy.verdict("mcp_tool", calls, 0).label == expected


def test_too_early_with_short_history() -> None:
    v = autopsy.verdict("card", 50, 500, days_of_data=29)
    assert v.label == "too_early"
    assert autopsy.verdict("card", 50, 500, days_of_data=30).label == "keep"


def test_reason_is_one_plain_line() -> None:
    v = autopsy.verdict("card", 12, 41)
    assert v.reason == "opened 41 times in 30 days, keep"
    assert "\n" not in autopsy.verdict("mcp_tool", 0, 0).reason
    assert autopsy.verdict("mcp_tool", 5, 0).reason == "called 5 times in 30 days, keep"
    assert autopsy.verdict("mcp_tool", 1, 0).reason == "called 1 time in 30 days, unused"


def test_unknown_kind_raises() -> None:
    with pytest.raises(ValueError):
        autopsy.verdict("page", 1, 1)


def test_seed_has_the_trip_planner_card() -> None:
    epics = {e.epic: e for e in autopsy.load_feature_keys(SEED.read_text())}
    assert [(k.kind, k.name) for k in epics[48].keys] == [("card", "trip")]
