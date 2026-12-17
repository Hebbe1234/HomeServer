from datetime import UTC, datetime, timedelta

from homeserver.news import (
    ACTIVE_WINDOW,
    DISMISS_TTL,
    BreakingCandidate,
    active_items,
    is_dismissal_live,
    item_id,
)

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


def cand(link: str, minutes_ago: int, title: str = "T") -> BreakingCandidate:
    return BreakingCandidate(link, title, "Avis", NOW - timedelta(minutes=minutes_ago))


def test_windows_are_three_hours_and_a_day() -> None:
    assert timedelta(hours=3) == ACTIVE_WINDOW
    assert timedelta(hours=24) == DISMISS_TTL


def test_item_id_is_stable_short_and_hides_nothing_but_the_link() -> None:
    assert item_id("https://x/1") == item_id("https://x/1")
    assert item_id("https://x/1") != item_id("https://x/2")
    assert len(item_id("https://x/1")) == 16


def test_active_items_newest_first_with_minutes_and_age_cutoff() -> None:
    items = active_items(
        [cand("https://x/old", 181), cand("https://x/a", 30), cand("https://x/b", 7)], set(), NOW
    )
    assert [i["link"] for i in items] == ["https://x/b", "https://x/a"]
    assert [i["minutes_ago"] for i in items] == [7, 30]
    assert items[0]["id"] == item_id("https://x/b")
    assert items[0]["source"] == "Avis"


def test_exactly_three_hours_is_still_active_and_future_clamps_to_zero() -> None:
    items = active_items([cand("https://x/e", 180), cand("https://x/f", -2)], set(), NOW)
    assert {i["link"]: i["minutes_ago"] for i in items} == {
        "https://x/e": 180,
        "https://x/f": 0,
    }


def test_dismissed_ids_are_hidden() -> None:
    items = active_items(
        [cand("https://x/a", 5), cand("https://x/b", 6)], {item_id("https://x/a")}, NOW
    )
    assert [i["link"] for i in items] == ["https://x/b"]


def test_dismissal_lives_24_hours() -> None:
    assert is_dismissal_live(NOW - timedelta(hours=23, minutes=59), NOW)
    assert not is_dismissal_live(NOW - timedelta(hours=24, minutes=1), NOW)
