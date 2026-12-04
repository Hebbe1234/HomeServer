from datetime import UTC, datetime, timedelta

from homeserver.edition import (
    CLOSING_LINE,
    FeedItem,
    build_edition,
    cluster_items,
)

NOW = datetime(2026, 12, 5, 6, 30, tzinfo=UTC)


def item(title: str, outlet: str, hours_ago: float = 2, local: bool = False) -> FeedItem:
    return FeedItem(
        title=title,
        link=f"https://example.test/{outlet}/{abs(hash(title)) % 10000}",
        outlet=outlet,
        published_at=NOW - timedelta(hours=hours_ago),
        local=local,
    )


def three_outlet_story() -> list[FeedItem]:
    return [
        item("Statsminister Mette Frederiksen aflyser topmøde i Bruxelles", "DR"),
        item("Mette Frederiksen aflyser topmødet i Bruxelles", "DR Indland", 3),
        item("Frederiksen aflyser topmøde i Bruxelles efter sygdom", "Nordjyske", 4, True),
    ]


def test_three_outlets_one_story_forms_one_cluster() -> None:
    stories = cluster_items(three_outlet_story())
    assert len(stories) == 1
    assert set(stories[0].outlets) == {"DR", "DR Indland", "Nordjyske"}
    assert len(stories[0].items) == 3


def test_false_positives_stay_separate() -> None:
    items = [
        item("Brand i lagerhal i Aalborg", "DR"),
        item("Brand i lejlighed i Odense", "DR Indland"),
        item("Ny aftale om skat på pension", "Nordjyske"),
    ]
    assert len(cluster_items(items)) == 3


def test_cap_at_seven() -> None:
    topics = [
        "Regeringen fremlægger finanslov",
        "Skjern vinder pokalfinale",
        "Orkanen Bodil rammer Jylland",
        "Ny vaccine godkendt",
        "Toget fra København afsporet",
        "Storm lukker Storebæltsbroen",
        "Rekordkulde i Grønland",
        "Zoologisk Have får pandaunger",
        "Lærere strejker i Esbjerg",
    ]
    ed = build_edition([item(t, "DR", i + 1) for i, t in enumerate(topics)], NOW)
    assert len(ed.stories) == 7


def test_local_slot_reserved_even_when_ranked_lower() -> None:
    topics = [
        "Regeringen fremlægger finanslov",
        "Skjern vinder pokalfinale",
        "Orkanen Bodil rammer Jylland",
        "Ny vaccine godkendt",
        "Toget fra København afsporet",
        "Storm lukker Storebæltsbroen",
        "Rekordkulde i Grønland",
        "Zoologisk Have får pandaunger",
    ]
    big = [item(t, o, 1 + i) for i, t in enumerate(topics) for o in ("DR", "DR Indland")]
    local = item("Aalborg Havn åbner ny færgerute", "Nordjyske", 20, True)
    ed = build_edition([*big, local], NOW)
    assert len(ed.stories) == 7
    assert any(s.local for s in ed.stories)
    assert any("Aalborg Havn" in s.headline for s in ed.stories)


def test_ranking_outlets_then_recency() -> None:
    items = [
        item("Ny vaccine godkendt i Danmark", "DR", 1),
        item("Rekordkulde i Grønland ramte byen", "DR", 10),
        item("Rekordkulde i Grønland ramte byen hårdt", "DR Indland", 12),
    ]
    ed = build_edition(items, NOW)
    assert "Grønland" in ed.stories[0].headline


def test_headline_is_neutral_shortest_deterministic() -> None:
    stories = cluster_items(three_outlet_story())
    assert stories[0].headline == "Mette Frederiksen aflyser topmødet i Bruxelles"


def test_closing_line() -> None:
    assert CLOSING_LINE == "That is the paper. You are done until tomorrow."
    assert build_edition([], NOW).closing == CLOSING_LINE


def test_weekend_mode_keeps_only_long_running_stories() -> None:
    running = [
        item("Retssag mod bandeleder fortsætter i Aarhus", "DR", 24 * 4),
        item("Retssag mod bandeleder fortsætter i Aarhus i dag", "DR Indland", 5),
    ]
    fresh = [item("Ny vaccine godkendt i Danmark", "DR", 3)]
    old_dead = [item("Gammel sag om cykelstier i Viborg", "DR", 24 * 5)]
    ed = build_edition([*running, *fresh, *old_dead], NOW, weekend=True)
    assert ed.weekend is True
    assert len(ed.stories) == 1
    assert "Retssag" in ed.stories[0].headline
    assert len(build_edition([*running, *fresh], NOW).stories) == 2


def test_deterministic_regardless_of_input_order() -> None:
    items = [
        *three_outlet_story(),
        item("Ny vaccine godkendt i Danmark", "DR", 1),
        item("Brand i lagerhal i Aalborg", "Nordjyske", 2, True),
    ]
    a = build_edition(items, NOW)
    b = build_edition(list(reversed(items)), NOW)
    assert a == b
