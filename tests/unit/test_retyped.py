from __future__ import annotations

from datetime import UTC, datetime, timedelta

from homeserver.retyped import MAX_QUOTE, Pattern, find_patterns

NOW = datetime(2026, 1, 28, 12, 0, tzinfo=UTC)  # a Wednesday, ISO week 5
PHONE = "make it work on the phone too, with the new layout"
CLONE = "never touch the shared clone, use a worktree instead"


def _p(days_ago: float, text: str, session: str = "s") -> tuple[datetime, str, str]:
    return NOW - timedelta(days=days_ago), session, text


def _one(prompts: list[tuple[datetime, str, str]]) -> Pattern:
    found = find_patterns(prompts, NOW)
    assert len(found) == 1
    return found[0]


def test_same_instruction_in_three_weeks_is_one_pattern() -> None:
    p = _one(
        [_p(1, PHONE), _p(8, PHONE + "!"), _p(15, "Make it work on the phone too, new layout")]
    )
    assert p.count == 3
    assert p.first_seen == NOW - timedelta(days=15)
    assert p.last_seen == NOW - timedelta(days=1)
    assert len(p.fingerprint) == 16


def test_three_times_in_one_week_is_none() -> None:
    assert find_patterns([_p(0, PHONE), _p(1, PHONE), _p(2, PHONE)], NOW) == []


def test_two_weeks_is_not_enough() -> None:
    assert find_patterns([_p(1, PHONE), _p(8, PHONE), _p(9, PHONE)], NOW) == []


def test_week_boundary_sunday_to_monday_counts_as_two_weeks() -> None:
    # 2026-01-25 is a Sunday (week 4), 2026-01-26 a Monday (week 5).
    sun = datetime(2026, 1, 25, 22, 0, tzinfo=UTC)
    mon = datetime(2026, 1, 26, 8, 0, tzinfo=UTC)
    wk3 = datetime(2026, 1, 14, 8, 0, tzinfo=UTC)
    assert len(find_patterns([(sun, "s", PHONE), (mon, "s", PHONE), (wk3, "s", PHONE)], NOW)) == 1
    two = [(sun, "s", PHONE), (mon, "s", PHONE), (datetime(2026, 1, 27, tzinfo=UTC), "s", PHONE)]
    assert find_patterns(two, NOW) == []


def test_window_is_28_days() -> None:
    inside = [_p(1, PHONE), _p(8, PHONE), _p(28, PHONE)]
    assert len(find_patterns(inside, NOW)) == 1
    outside = [_p(1, PHONE), _p(8, PHONE), _p(28.01, PHONE)]
    assert find_patterns(outside, NOW) == []


def test_future_prompts_are_ignored() -> None:
    assert find_patterns([_p(-1, PHONE), _p(8, PHONE), _p(15, PHONE)], NOW) == []


def test_unrelated_prompts_do_not_merge() -> None:
    mixed = [_p(1, PHONE), _p(8, CLONE), _p(15, PHONE), _p(16, CLONE), _p(22, PHONE), _p(23, CLONE)]
    found = find_patterns(mixed, NOW)
    assert len(found) == 2
    assert {p.count for p in found} == {3}
    assert len({p.fingerprint for p in found}) == 2


def test_short_prompts_are_ignored() -> None:
    short = "fix it now please"  # fewer than 4 tokens after normalising
    assert find_patterns([_p(1, short), _p(8, short), _p(15, short)], NOW) == []


def test_similarity_threshold() -> None:
    # tokens: a b c d e f -> variant adds g, h: Jaccard 6/8 = 0.75 merges
    base = "alpha bravo charlie delta echo foxtrot"
    close = base + " golf hotel"
    far = "alpha bravo charlie xray yankee zulu"  # 3/9 = 0.33 stays apart
    assert len(find_patterns([_p(1, base), _p(8, close), _p(15, base)], NOW)) == 1
    assert find_patterns([_p(1, base), _p(8, far), _p(15, base)], NOW) == []


def test_fingerprint_stable_when_occurrence_added() -> None:
    three = [_p(1, PHONE), _p(8, PHONE), _p(15, PHONE)]
    before = _one(three)
    after = _one([*three, _p(0.5, "make it work on the phone too, with the new layout!!")])
    assert after.count == 4
    assert after.fingerprint == before.fingerprint
    assert find_patterns(list(reversed(three)), NOW)[0].fingerprint == before.fingerprint


def test_quotes_are_two_shortest_distinct_and_truncated() -> None:
    long_text = PHONE + " " + "x" * 200
    p = _one([_p(1, long_text), _p(8, PHONE), _p(15, PHONE + " now"), _p(16, PHONE)])
    assert p.quotes == (PHONE, PHONE + " now")
    q = _one([_p(1, long_text), _p(8, long_text + "y"), _p(15, long_text + "z")])
    assert len(q.quotes[0]) == MAX_QUOTE == 120
    assert q.quotes[0].endswith("…")
    assert q.quotes[0].startswith(PHONE)


def test_single_quote_when_all_texts_identical() -> None:
    p = _one([_p(1, PHONE), _p(8, PHONE), _p(15, PHONE)])
    assert p.quotes == (PHONE,)
