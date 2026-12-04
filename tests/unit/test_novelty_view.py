from datetime import date, timedelta

from homeserver.novelty import DomainScore
from homeserver.novelty_view import build_novelty

TODAY = date(2026, 12, 4)  # Friday
MONDAY = date(2026, 11, 30)


def _week(n_back: int) -> date:
    return MONDAY - timedelta(weeks=n_back)


def _score(new: int, distinct: int) -> DomainScore:
    return DomainScore(new=new, distinct=distinct, index=new / distinct)


def test_unknown_without_snapshots() -> None:
    assert build_novelty({}, TODAY).status == "unknown"


def test_stale_when_the_newest_snapshot_is_old() -> None:
    result = build_novelty({_week(3): {"films": _score(1, 2)}}, TODAY)
    assert result.status == "stale" and result.line is None


def test_index_is_mean_and_line_names_the_stalest() -> None:
    snaps = {MONDAY: {"calendar": _score(0, 10), "films": _score(2, 4)}}
    result = build_novelty(snaps, TODAY)
    assert result.status == "ok"
    assert result.index == 0.25
    assert result.stalest == "calendar"
    assert result.line == (
        "Novelty index 0.25 (1 is all new); stalest: 0 new calendar items in the last 30 days"
    )
    assert result.note is None


def test_line_counts_consecutive_weeks_without_new_items() -> None:
    snaps = {_week(i): {"calendar": _score(0, 8)} for i in range(5)}
    snaps[_week(5)] = {"calendar": _score(3, 8)}
    result = build_novelty(snaps, TODAY)
    assert result.line is not None and "0 new calendar items in 5 weeks" in result.line


def test_line_when_stalest_still_has_new_items() -> None:
    result = build_novelty({MONDAY: {"books": _score(1, 10)}}, TODAY)
    assert result.line is not None and "1 of 10 authors were new in the last 30 days" in result.line


def test_note_only_after_three_consecutive_low_weeks() -> None:
    low = {"calendar": _score(1, 20)}  # 0.05
    two = build_novelty(
        {_week(0): low, _week(1): low, _week(2): {"calendar": _score(5, 10)}}, TODAY
    )
    assert two.low_weeks == 2 and two.note is None
    three = build_novelty({_week(i): low for i in range(3)}, TODAY)
    assert three.low_weeks == 3
    assert three.note is not None and three.note.startswith("Novelty has been low for 3 weeks.")


def test_a_missing_week_breaks_the_streak() -> None:
    low = {"calendar": _score(1, 20)}
    result = build_novelty({_week(0): low, _week(1): low, _week(3): low}, TODAY)
    assert result.low_weeks == 2 and result.note is None


def test_threshold_is_exclusive() -> None:
    edge = {"calendar": DomainScore(new=3, distinct=20, index=0.15)}
    assert build_novelty({_week(i): edge for i in range(3)}, TODAY).note is None
