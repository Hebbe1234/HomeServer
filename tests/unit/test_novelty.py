from datetime import date, timedelta

from homeserver.novelty import (
    DomainScore,
    normalise_key,
    novelty_scores,
    overall_index,
    score_domain,
    stalest_domain,
)

TODAY = date(2026, 12, 4)


def d(days_ago: int) -> date:
    return TODAY - timedelta(days=days_ago)


def test_normalise_key_folds_case_accents_and_punctuation() -> None:
    assert normalise_key("  Café  Møller! ") == "cafe møller"
    assert normalise_key("The  Godfather: Part II") == normalise_key("the godfather part ii")
    assert normalise_key("Ærø") == "ærø"
    assert normalise_key("  !! ") == ""


def test_new_means_not_seen_in_prior_90_days() -> None:
    items = [
        (d(100), "Yoga"),  # prior window
        (d(10), "yoga"),  # repeat, not new
        (d(5), "Pottery"),  # new
        (d(4), "Pottery!"),  # same key, counted once
        (d(3), "Climbing"),  # new
    ]
    score = score_domain(items, TODAY)
    assert score == DomainScore(new=2, distinct=3, index=2 / 3)


def test_window_boundaries() -> None:
    items = [
        (d(120), "ancient"),  # before the prior window: ignored, so later use is new
        (d(119), "oldest prior"),
        (d(30), "a"),  # the 30th day back is the prior window's last day
        (d(29), "oldest window"),
        (d(0), "today"),
        (d(-1), "future"),  # after today: ignored
        (d(29), "ancient"),
        (d(20), "oldest prior"),  # seen 119 days ago: not new
        (d(20), "a"),  # seen 30 days ago: not new
    ]
    score = score_domain(items, TODAY)
    assert score is not None
    # new: oldest window, today, ancient; repeats: a, oldest prior
    assert (score.new, score.distinct) == (3, 5)


def test_blank_keys_are_ignored() -> None:
    assert score_domain([(d(1), "  "), (d(2), "!!")], TODAY) is None


def test_domain_without_data_in_window_or_baseline_is_skipped() -> None:
    assert score_domain([], TODAY) is None
    assert score_domain([(d(100), "x")], TODAY) is None  # nothing in the last 30 days
    # No history to compare with: everything would be "new", which says nothing.
    assert score_domain([(d(3), "x"), (d(2), "y")], TODAY) is None


def test_all_repeats_is_zero() -> None:
    score = score_domain([(d(60), "x"), (d(2), "x"), (d(1), "x")], TODAY)
    assert score == DomainScore(new=0, distinct=1, index=0.0)


def test_novelty_scores_skips_empty_domains_and_overall_is_mean() -> None:
    scores = novelty_scores(
        {
            "films": [(d(60), "a"), (d(3), "a"), (d(2), "b")],  # 1/2
            "books": [(d(60), "p"), (d(3), "p")],  # 0/1
            "events": [],
        },
        TODAY,
    )
    assert set(scores) == {"films", "books"}
    assert overall_index(scores) == 0.25
    assert overall_index({}) is None


def test_stalest_domain_is_lowest_index_with_stable_ties() -> None:
    scores = {
        "films": DomainScore(new=1, distinct=2, index=0.5),
        "books": DomainScore(new=0, distinct=3, index=0.0),
        "events": DomainScore(new=0, distinct=1, index=0.0),
    }
    assert stalest_domain(scores) == "books"  # tie on index: more distinct items, then name
    assert stalest_domain({}) is None
