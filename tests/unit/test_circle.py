from datetime import date, timedelta

from homeserver.circle import Person, person_occurrences, person_stats

D = date(2026, 12, 9)
PEOPLE = [Person("Mette"), Person("Mads", ("Madsen",)), Person("Ann"), Person("Lars"), Person("Bo")]


def occ(*titles: str) -> dict[str, list[date]]:
    return person_occurrences([(t, D) for t in titles], PEOPLE)


def who(title: str) -> set[str]:
    return {n for n, d in occ(title).items() if d}


def test_danish_and_english_titles() -> None:
    assert who("Frokost med Mads") == {"Mads"}
    assert who("Dinner with Mette") == {"Mette"}
    assert who("Mette og Lars hos os") == {"Mette", "Lars"}


def test_whole_word_only() -> None:
    assert who("Metteville") == set()
    assert who("Annual review") == set()


def test_case_insensitive_and_alias() -> None:
    assert who("kaffe med mette") == {"Mette"}
    assert who("Aftensmad hos MADSEN") == {"Mads"}


def test_common_word_needs_capital_or_alias() -> None:
    assert who("bo i sommerhus") == set()
    assert who("Frokost med Bo") == {"Bo"}
    people = [Person("Bo", ("bobo",))]
    assert person_occurrences([("hej bobo", D)], people)["Bo"] == [D]


def test_distinct_days() -> None:
    r = person_occurrences([("Mette kaffe", D), ("Mette frokost", D)], PEOPLE)
    assert r["Mette"] == [D]


def _every(weeks: int, n: int, end: date) -> list[date]:
    return [end - timedelta(weeks=weeks * i) for i in range(n)]


def test_weekly_excluded() -> None:
    assert person_stats(_every(1, 6, D), D) is None


def test_fewer_than_three_excluded() -> None:
    assert person_stats(_every(5, 2, D), D) is None


def test_every_five_weeks_unseen_nine() -> None:
    last = D - timedelta(weeks=9)
    s = person_stats(_every(5, 4, last), D)
    assert s is not None
    assert s.last_seen == last and s.median_gap == 35 and s.count == 4
    assert s.ratio == 1.8


def test_target_gap_override() -> None:
    days = _every(1, 5, D - timedelta(days=28))
    assert person_stats(days, D) is None
    s = person_stats(days, D, target_gap_days=14)
    assert s is not None and s.ratio == 2.0
