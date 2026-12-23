from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from homeserver.sources.base import Record
from homeserver.squeeze import Squeezer, Thresholds, top_squeezer

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
GB = 1_000_000_000


def sample(hours_ago: int, swap_pct: float = 10, claude_rss: int = 0) -> Record:
    at = NOW - timedelta(hours=hours_ago)
    return Record(
        "squeeze",
        "pressure",
        at.isoformat(),
        {
            "swap_total_bytes": 4 * GB,
            "swap_used_bytes": int(4 * GB * swap_pct / 100),
            "claude_rss_bytes": claude_rss,
            "claude_processes": 2,
        },
        at,
    )


def series(pct: float, hours: int = 7, **kw: Any) -> list[Record]:
    return [sample(h, pct, **kw) for h in range(hours - 1, -1, -1)]


def ledger(
    cache_gb: float = 1.0, containers: list[tuple[str, int, int]] | None = None
) -> dict[str, Any]:
    return {
        "build_cache_bytes": int(cache_gb * GB),
        "containers": [
            {"name": n, "mem_bytes": u, "mem_limit_bytes": lim}
            for n, u, lim in (containers or [("jellyfin", 500_000_000, 1_500_000_000)])
        ],
    }


def test_healthy_box_has_no_verdict() -> None:
    assert top_squeezer(series(30), ledger()) is None
    assert top_squeezer([], None) is None


def test_swap_high_for_six_hours_names_swap_and_the_biggest_container() -> None:
    verdict = top_squeezer(series(90), ledger(), now=NOW)

    assert verdict is not None
    assert (verdict.kind, verdict.name) == ("swap", "swap")
    assert "swap above 80% for 6 h" in verdict.detail
    assert verdict.fix == "trim jellyfin limit"
    assert "swap" in verdict.text and "trim jellyfin limit" in verdict.text


def test_swap_high_for_less_than_six_hours_is_not_a_squeeze() -> None:
    assert top_squeezer(series(90, hours=5), ledger()) is None
    # a dip below the threshold inside the window restarts the run
    records = series(90, hours=7)
    records[3] = sample(3, 40)
    assert top_squeezer(records, ledger()) is None


def test_stale_pressure_samples_give_no_swap_verdict() -> None:
    old = [sample(h + 10, 95) for h in range(8)]
    assert top_squeezer(old, ledger(), now=NOW) is None


def test_swap_without_ledger_suggests_trimming_a_limit() -> None:
    verdict = top_squeezer(series(90), None)
    assert verdict is not None and verdict.fix == "trim a container limit"


def test_swap_with_agents_dominating_suggests_fewer_agents() -> None:
    verdict = top_squeezer(series(90, claude_rss=3 * GB), ledger())
    assert verdict is not None and verdict.fix == "fewer parallel agents"


def test_container_above_90_percent_of_its_limit() -> None:
    led = ledger(containers=[("app", 300, 1000), ("jellyfin", 1_450_000_000, 1_500_000_000)])
    verdict = top_squeezer(series(20), led)
    assert verdict == Squeezer(
        "container",
        "jellyfin",
        "jellyfin uses 97% of its memory limit",
        "trim jellyfin usage or raise its limit",
    )


def test_build_cache_above_the_cap_names_the_cache() -> None:
    verdict = top_squeezer(series(20), ledger(cache_gb=63.5))
    assert verdict is not None
    assert (verdict.kind, verdict.fix) == ("build_cache", "prune build cache")
    assert "63.5 GB" in verdict.detail and "cap 10 GB" in verdict.detail


@pytest.mark.parametrize(
    ("cache_gb", "cap", "flagged"), [(9.9, 10, False), (10.1, 10, True), (50, 0, False)]
)
def test_build_cache_cap_boundary_and_zero_disables(
    cache_gb: float, cap: int, flagged: bool
) -> None:
    verdict = top_squeezer(series(20), ledger(cache_gb=cache_gb), Thresholds(cache_cap_gb=cap))
    assert (verdict is not None) is flagged


def test_agents_dominating_while_swap_is_tight() -> None:
    led = ledger(containers=[("app", 500_000_000, 1_000_000_000)])
    verdict = top_squeezer(series(85, hours=2, claude_rss=2 * GB), led)
    assert verdict is not None and verdict.kind == "agents"
    assert verdict.fix == "fewer parallel agents"
    # the same share with low swap is fine
    assert top_squeezer(series(20, claude_rss=2 * GB), led) is None


def test_swap_outranks_cache_and_container() -> None:
    led = ledger(cache_gb=60, containers=[("a", 95, 100)])
    verdict = top_squeezer(series(90), led)
    assert verdict is not None and verdict.kind == "swap"
