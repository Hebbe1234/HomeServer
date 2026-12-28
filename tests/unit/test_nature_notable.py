from datetime import date

from homeserver.sources.nature.notable import BaselineWeek, Sighting, notable

TODAY = date(2026, 11, 30)  # ISO week 49; the recent weeks are 47 (Nov 16), 48 and 49
W47, W48, W49 = date(2026, 11, 16), date(2026, 11, 23), date(2026, 11, 30)


def s(species: str, week: date, count: int = 1, km: float = 8.0) -> Sighting:
    return Sighting(species, week, count, km)


def b(species: str, year: int, week: int, count: int = 3) -> BaselineWeek:
    return BaselineWeek(species, year, week, count)


def test_nothing_notable_returns_none() -> None:
    sightings = [s("Parus major", W48, 5), s("Parus major", date(2026, 10, 12), 5)]
    baseline = [b("Parus major", 2025, 48, 5), b("Parus major", 2024, 48, 5)]
    assert notable(sightings, baseline, TODAY) is None
    assert notable([], [], TODAY) is None


def test_first_of_season_when_absent_for_eight_weeks_but_seen_in_earlier_years() -> None:
    sightings = [s("Grus grus", W48, 4, 6.0), s("Parus major", W48, 5)]
    baseline = [b("Grus grus", 2025, 48), b("Grus grus", 2024, 49), b("Parus major", 2025, 48)]
    # Parus major was seen all autumn; Grus grus was not
    sightings.append(s("Parus major", date(2026, 10, 5), 5))
    assert notable(sightings, baseline, TODAY) == (
        "First Grus grus of the season: 4 logged, nearest 6 km away"
    )


def test_not_first_of_season_when_seen_within_the_previous_eight_weeks() -> None:
    sightings = [s("Grus grus", W48, 4), s("Grus grus", date(2026, 10, 5), 2)]
    baseline = [b("Grus grus", 2025, 48)]
    assert notable(sightings, baseline, TODAY) is None


def test_old_sighting_outside_eight_weeks_does_not_block_first_of_season() -> None:
    sightings = [s("Grus grus", W48, 4), s("Grus grus", date(2026, 8, 3), 2)]
    baseline = [b("Grus grus", 2025, 48)]
    assert notable(sightings, baseline, TODAY) is not None


def test_rare_nearby_needs_near_and_little_baseline() -> None:
    near = [s("Buteo lagopus", W48, 1, 3.0)]
    assert notable(near, [], TODAY) == "Rare nearby: Buteo lagopus, 1 logged 3 km away"
    # rare in the baseline too (<= 2 across the matching weeks) still counts
    assert notable(near, [b("Buteo lagopus", 2025, 48, 2)], TODAY) is not None
    # too far away
    assert notable([s("Buteo lagopus", W48, 1, 9.0)], [], TODAY) is None


def test_common_species_is_not_rare_even_when_near() -> None:
    sightings = [s("Parus major", W48, 2, 1.0), s("Parus major", date(2026, 10, 5), 2)]
    assert notable(sightings, [b("Parus major", 2025, 48, 30)], TODAY) is None


def test_unusual_count_against_baseline_mean() -> None:
    sightings = [
        s("Anser brachyrhynchus", W48, 30),
        s("Anser brachyrhynchus", date(2026, 10, 5), 1),
    ]
    baseline = [b("Anser brachyrhynchus", 2025, 48, 6), b("Anser brachyrhynchus", 2024, 48, 3)]
    # mean over 3 years = 3, recent total 30
    assert notable(sightings, baseline, TODAY) == (
        "Unusually many Anser brachyrhynchus: 30 logged (about 3 in a normal year)"
    )


def test_unusual_count_needs_a_minimum_and_a_multiple() -> None:
    base = [b("Xus yus", 2025, 48, 30)]  # mean over three years: 10
    prior = s("Xus yus", date(2026, 10, 5), 1)
    assert notable([s("Xus yus", W48, 25), prior], base, TODAY) is None  # under 3x the mean
    assert notable([s("Xus yus", W48, 40), prior], base, TODAY) is not None
    small = [b("Xus yus", 2025, 48, 1)]
    assert notable([s("Xus yus", W48, 15), prior], small, TODAY) is None  # under the minimum


def test_baseline_only_counts_matching_iso_weeks() -> None:
    # a flock logged in week 20 of earlier years says nothing about week 48
    sightings = [s("Anser anser", W48, 30), s("Anser anser", date(2026, 10, 5), 1)]
    baseline = [b("Anser anser", 2025, 20, 300)]
    assert notable(sightings, baseline, TODAY) is not None


def test_old_weeks_are_not_recent() -> None:
    assert notable([s("Buteo lagopus", date(2026, 10, 5), 1, 1.0)], [], TODAY) is None


def test_tie_break_order_rare_then_first_then_unusual() -> None:
    prior = s("Anser fabalis", date(2026, 10, 5), 1)
    rare = s("Buteo lagopus", W48, 1, 4.0)
    first = s("Grus grus", W48, 4, 2.0)
    unusual = s("Anser fabalis", W48, 60)
    baseline = [b("Grus grus", 2025, 48), b("Anser fabalis", 2025, 48, 3)]
    both = [rare, first, unusual, prior]
    assert notable(both, baseline, TODAY) == "Rare nearby: Buteo lagopus, 1 logged 4 km away"
    assert notable([first, unusual, prior], baseline, TODAY) == (
        "First Grus grus of the season: 4 logged, nearest 2 km away"
    )
    assert notable([unusual, prior], baseline, TODAY) is not None


def test_ties_inside_a_kind_prefer_closest_then_name() -> None:
    a = s("Aquila chrysaetos", W48, 1, 4.0)
    z = s("Zonotrichia albicollis", W48, 1, 2.0)
    assert notable([a, z], [], TODAY) == "Rare nearby: Zonotrichia albicollis, 1 logged 2 km away"
    twin = s("Bubo bubo", W48, 1, 4.0)
    assert notable([twin, a], [], TODAY) == "Rare nearby: Aquila chrysaetos, 1 logged 4 km away"
    assert notable([a, twin], [], TODAY) == notable([twin, a], [], TODAY)


def test_line_uses_the_danish_name_when_the_sighting_has_one() -> None:
    today = date(2026, 12, 1)
    seen = [Sighting("Grus grus", date(2026, 11, 23), 4, 6.0, "Trane")]
    base = [BaselineWeek("Grus grus", 2025, 48, 3)]
    line = notable(seen, base, today)
    assert line is not None
    assert "Trane" in line
    assert "Grus grus" not in line
