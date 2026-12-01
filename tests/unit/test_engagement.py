from datetime import date, timedelta

from homeserver.engagement import ACTION_KINDS, engagement

TODAY = date(2026, 12, 1)
OLD = TODAY - timedelta(days=60)


def rows(card: str, views: int, actions: int, first: date = OLD):
    """Counts inside the window, plus one old view on `first` (outside the window if old)."""
    day = TODAY - timedelta(days=3)
    out = [(first, card, "view", 1), (day, card, "view", views)]
    if actions:
        out.append((day, card, "tap", actions))
    return out


def by_card(rs, **kw):
    return {c.card: c for c in engagement(rs, TODAY, **kw)}


def test_rates_and_counts() -> None:
    cards = by_card(rows("a", 40, 10))
    a = cards["a"]
    assert (a.views, a.actions, a.action_rate) == (40, 10, 0.25)  # the 60-day-old row is outside
    assert a.first_seen == OLD
    assert not a.dead


def test_dead_needs_20_views_no_action_past_grace() -> None:
    cards = by_card(rows("d", 20, 0) + rows("few", 19, 0) + rows("used", 30, 1))
    assert cards["d"].dead
    assert not cards["few"].dead
    assert not cards["used"].dead


def test_new_card_in_grace_is_never_dead() -> None:
    recent = TODAY - timedelta(days=5)
    assert not by_card(rows("new", 500, 0, recent))["new"].dead


def test_grace_is_from_first_seen_not_window() -> None:
    rs = rows("c", 30, 0, TODAY - timedelta(days=20))  # 20 < 21 days
    assert not by_card(rs)["c"].dead
    assert by_card(rs, grace=timedelta(days=10))["c"].dead


def test_protected_never_dead() -> None:
    cards = by_card(rows("server-health", 99, 0) + rows("x", 99, 0))
    assert not cards["server-health"].dead
    assert cards["server-health"].protected
    assert cards["x"].dead


def test_swipe_and_close_are_not_actions() -> None:
    assert "swipe" not in ACTION_KINDS and "close" not in ACTION_KINDS
    rs = [*rows("s", 30, 0), (TODAY, "s", "swipe", 9), (TODAY, "s", "close", 9)]
    assert by_card(rs)["s"].dead


def test_sorted_dead_first_then_most_views() -> None:
    cs = engagement(rows("a", 30, 5) + rows("b", 50, 0) + rows("c", 25, 0), TODAY)
    assert [c.card for c in cs] == ["b", "c", "a"]
