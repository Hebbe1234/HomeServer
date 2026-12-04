from homeserver.wish_log import classify, normalise_term


def test_exception_is_error() -> None:
    assert classify(None, error=True) == "error"


def test_ok_false_is_error() -> None:
    assert classify({"ok": False, "reason": "x"}) == "error"


def test_empty_values() -> None:
    for value in (None, [], {}, "", {"result": []}, {"result": None}):
        assert classify(value) == "empty", value


def test_no_data_markers_are_empty() -> None:
    assert classify({"available": False, "reason": "no weather data yet"}) == "empty"
    assert classify({"status": "no data"}) == "empty"
    assert classify({"total": 0, "groups": []}) == "empty"


def test_stale_flag() -> None:
    assert classify({"temperature_c": 3, "stale": True}) == "stale"
    assert classify({"result": [{"stale": True}]}) == "ok"  # only the top level counts


def test_ok() -> None:
    assert classify({"temperature_c": 3, "stale": False}) == "ok"
    assert classify({"result": [1]}) == "ok"
    assert classify({"ok": True, "n": 1}) == "ok"


def test_normalise_term() -> None:
    assert normalise_term("  Kunst   MUSEUM ") == "kunst museum"
    assert normalise_term("x" * 500) == "x" * 80
    assert normalise_term("   ") is None
    assert normalise_term(None) is None


# --- weekly aggregation -------------------------------------------------------------------

from datetime import UTC, datetime, timedelta  # noqa: E402

from homeserver.wish_log import WishRow, build_wish_log  # noqa: E402

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)


def _row(days: float, kind: str, name: str, outcome: str, term: str | None = None) -> WishRow:
    return WishRow(NOW - timedelta(days=days), kind, name, outcome, term)


def test_groups_and_ranks_gaps_deterministically() -> None:
    rows = [
        _row(1, "tool", "get_a", "empty"),
        _row(2, "tool", "get_a", "error"),
        _row(2, "tool", "get_a", "ok"),
        _row(1, "tool", "get_b", "empty"),
        _row(3, "tool", "get_b", "empty"),
        _row(3, "tool", "get_c", "empty"),  # one gap only: not listed
        _row(1, "search", "search", "empty", "kunst"),
        _row(2, "search", "search", "empty", "kunst"),
        _row(2, "search", "search", "stale", "kunst"),
        _row(2, "search", "search", "empty", "other"),
        _row(9, "tool", "get_a", "error"),  # outside the 7 days
    ]
    out = build_wish_log(rows, NOW)
    assert [(g["kind"], g["name"], g["gaps"]) for g in out["gaps"]] == [
        ("search", "kunst", 3),
        ("tool", "get_a", 2),
        ("tool", "get_b", 2),
    ]
    assert out["gaps"][1]["counts"] == {"ok": 1, "empty": 1, "error": 1, "stale": 0}
    assert build_wish_log(list(reversed(rows)), NOW) == out
    assert out["window_days"] == 7


def test_silently_broken_needs_14_days_of_all_bad() -> None:
    def span(first_day: float, outcomes: list[str]) -> list[WishRow]:
        step = first_day / max(len(outcomes) - 1, 1)
        return [_row(first_day - i * step, "tool", "get_x", o) for i, o in enumerate(outcomes)]

    young = build_wish_log(span(10, ["empty", "error", "empty"]), NOW)
    assert young["silently_broken"] == []
    full = build_wish_log(span(14, ["empty", "error", "empty"]), NOW)
    assert [b["name"] for b in full["silently_broken"]] == ["get_x"]
    assert full["silently_broken"][0]["calls"] == 3
    mixed = build_wish_log(span(14, ["empty", "ok", "empty"]), NOW)
    assert mixed["silently_broken"] == []
    stale = build_wish_log(span(14, ["empty", "stale", "empty"]), NOW)
    assert stale["silently_broken"] == []  # stale is not all-empty/error


def test_searches_are_never_flagged_silently_broken() -> None:
    rows = [_row(14, "search", "search", "empty", "x"), _row(1, "search", "search", "empty", "x")]
    assert build_wish_log(rows, NOW)["silently_broken"] == []


def test_empty_log() -> None:
    assert build_wish_log([], NOW) == {"window_days": 7, "gaps": [], "silently_broken": []}


def test_gap_has_last_seen_of_latest_gap_call() -> None:
    rows = [
        _row(3, "tool", "get_a", "empty"),
        _row(1, "tool", "get_a", "error"),
        _row(0.5, "tool", "get_a", "ok"),  # not a gap: does not count as last seen
    ]
    gap = build_wish_log(rows, NOW)["gaps"][0]
    assert gap["last_seen"] == (NOW - timedelta(days=1)).isoformat()


def test_review_line_names_top_three_gaps_and_broken_tools() -> None:
    from homeserver.wish_log import review_line

    out = {
        "gaps": [
            {"kind": "search", "name": "kunst", "gaps": 5},
            {"kind": "tool", "name": "get_a", "gaps": 4},
            {"kind": "tool", "name": "get_b", "gaps": 3},
            {"kind": "tool", "name": "get_c", "gaps": 2},
        ],
        "silently_broken": [{"name": "get_z"}],
    }
    assert review_line(out) == (
        "Asked but missing: search 'kunst' (5), get_a (4), get_b (3); silently broken: get_z"
    )
    assert review_line({"gaps": [], "silently_broken": [{"name": "get_z"}]}) == (
        "Asked but missing: silently broken: get_z"
    )
    assert review_line({"gaps": [], "silently_broken": []}) is None
