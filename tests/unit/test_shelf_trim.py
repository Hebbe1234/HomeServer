from dataclasses import replace
from datetime import UTC, datetime, timedelta

from homeserver.shelf_trim import GB, ShelfTitle, keep_score, shelf_trim

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def title(key: str = "radarr:1", **kw: object) -> ShelfTitle:
    base = ShelfTitle(
        key=key,
        title="Film",
        service="radarr",
        size_bytes=10 * GB,
        added=NOW - timedelta(days=400),
        last_played=None,
        played=None,
    )
    return replace(base, **kw)  # type: ignore[arg-type]


def test_neutral_title_scores_fifty_minus_size_tiebreak() -> None:
    v = keep_score(title(size_bytes=0), NOW)
    assert v.score == 50 and v.protected is False


def test_recent_play_raises_score_and_old_play_lowers_it() -> None:
    recent = keep_score(title(last_played=NOW - timedelta(days=10), played=True), NOW)
    mid = keep_score(title(last_played=NOW - timedelta(days=100), played=True), NOW)
    old = keep_score(title(last_played=NOW - timedelta(days=700), played=True), NOW)
    never = keep_score(title(played=False), NOW)
    assert recent.score > mid.score > 50 > old.score
    assert never.score < 50
    assert "played 10 days ago" in recent.reason
    assert "never played" in never.reason


def test_high_rating_raises_and_low_rating_lowers() -> None:
    assert keep_score(title(rating=4.5), NOW).score > 50
    assert keep_score(title(rating=1.0), NOW).score < 50
    assert "rated 4.5" in keep_score(title(rating=4.5), NOW).reason


def test_watchlist_and_duel_rank_raise_score() -> None:
    assert keep_score(title(on_watchlist=True), NOW).score > 50
    top = keep_score(title(duel_rank=3), NOW)
    low = keep_score(title(duel_rank=40), NOW)
    assert top.score > low.score > 50
    assert "Duel" in top.reason


def test_unfinished_recent_is_kept_and_abandoned_is_lowered() -> None:
    resume = keep_score(
        title(last_played=NOW - timedelta(days=20), played=False, progress=0.5), NOW
    )
    abandoned = keep_score(
        title(last_played=NOW - timedelta(days=300), played=False, progress=0.5), NOW
    )
    assert resume.score > 50 > abandoned.score
    assert "abandoned at 50%" in abandoned.reason


def test_progress_outside_ten_to_ninety_is_not_unfinished() -> None:
    base = title(last_played=NOW - timedelta(days=300), played=False)
    assert keep_score(replace(base, progress=0.95), NOW).score == keep_score(base, NOW).score
    assert keep_score(replace(base, progress=0.05), NOW).score == keep_score(base, NOW).score


def test_recently_added_raises_score() -> None:
    v = keep_score(title(added=NOW - timedelta(days=10)), NOW)
    assert v.score > 50
    assert "added 10 days ago" in v.reason


def test_size_is_only_a_tiebreak() -> None:
    small = keep_score(title(size_bytes=1 * GB), NOW)
    big = keep_score(title(size_bytes=80 * GB), NOW)
    assert small.score == big.score
    assert small.raw > big.raw


def test_score_is_clamped() -> None:
    best = title(
        last_played=NOW - timedelta(days=1),
        played=True,
        rating=5,
        on_watchlist=True,
        duel_rank=1,
        added=NOW - timedelta(days=1),
    )
    assert keep_score(best, NOW).score == 100


def test_protected_tag_is_excluded() -> None:
    t = title(tags=frozenset({7}), played=False)
    assert keep_score(t, NOW, protected_tags=frozenset({7})).protected is True
    result = shelf_trim([t], NOW, protected_tags=frozenset({7}))
    assert result.candidates == [] and result.freed_bytes == 0


def test_abandoned_big_film_ranks_first_and_loved_ones_are_left_out() -> None:
    abandoned = title(
        "radarr:1",
        title="Abandoned",
        size_bytes=60 * GB,
        last_played=NOW - timedelta(days=300),
        played=False,
        progress=0.5,
    )
    abandoned_small = replace(abandoned, key="radarr:2", title="Small", size_bytes=2 * GB)
    never = title("radarr:3", title="Never", played=False)
    loved = title("radarr:4", title="Loved", rating=5, last_played=NOW - timedelta(days=5))
    recent = title("radarr:5", title="Recent", last_played=NOW - timedelta(days=3), played=True)
    result = shelf_trim([loved, never, abandoned_small, recent, abandoned], NOW)
    assert [c.title for c in result.candidates] == ["Abandoned", "Small", "Never"]
    assert result.freed_bytes == (60 + 2 + 10) * GB
    assert result.freed_gb == 72.0


def test_at_most_ten_candidates() -> None:
    many = [title(f"radarr:{i}", title=f"F{i}", played=False) for i in range(15)]
    result = shelf_trim(many, NOW)
    assert len(result.candidates) == 10
    assert result.freed_bytes == 100 * GB
