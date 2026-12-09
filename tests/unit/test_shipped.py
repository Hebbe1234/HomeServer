from datetime import UTC, datetime, timedelta

import pytest

from homeserver.shipped import MAX_ITEMS, ShippedItem, build_shipped
from homeserver.sources.github.client import ShippedPr

NOW = datetime(2026, 12, 6, 8, 0, tzinfo=UTC)


def pr(
    number: int,
    title: str,
    days_ago: float = 1,
    author: str = "agent",
    labels: list[str] | None = None,
) -> ShippedPr:
    return ShippedPr(number, title, NOW - timedelta(days=days_ago), author, labels or [])


def test_empty_week_gives_empty_list() -> None:
    assert build_shipped([], NOW) == []


@pytest.mark.parametrize(
    "p",
    [
        pr(1, "chore: tidy"),
        pr(2, "Chore: tidy"),
        pr(3, "test: more tests"),
        pr(4, "tests: more tests"),
        pr(5, "ci: speed up"),
        pr(6, "deps: update"),
        pr(7, "docs: wording"),
        pr(8, "refactor: split module"),
        pr(9, "Bump httpx from 0.28.1 to 0.29.0"),
        pr(10, "Day: a thing", labels=["chore"]),
        pr(11, "Day: a thing", author="dependabot[bot]"),
        pr(12, "chore(deps): bump x"),
    ],
)
def test_skipped_prs_are_dropped(p: ShippedPr) -> None:
    assert build_shipped([p], NOW) == []


def test_single_pr_gives_sentence_and_link() -> None:
    [item] = build_shipped([pr(20, "Edition: daily build job (#20)")], NOW)
    assert item == ShippedItem(
        area="Edition", sentence="Edition: daily build job", link="#/edition"
    )


def test_same_prefix_groups_with_more_count_and_uses_latest_title() -> None:
    items = build_shipped(
        [
            pr(30, "Circle: pure name matching", days_ago=3),
            pr(31, "Circle: weekly review rows", days_ago=1),
            pr(32, "circle: admin section", days_ago=2),
        ],
        NOW,
    )
    assert [i.sentence for i in items] == ["Circle: weekly review rows (+2 more)"]
    assert items[0].area == "Circle"


def test_pr_without_prefix_shows_cleaned_title() -> None:
    [item] = build_shipped([pr(40, "add papercut button on every screen (#40)")], NOW)
    assert item.area == "Add papercut button on every screen"
    assert item.sentence == "Add papercut button on every screen"
    assert item.link is None


def test_unknown_area_has_no_link() -> None:
    [item] = build_shipped([pr(41, "Zebra: stripes")], NOW)
    assert item.link is None


def test_only_last_seven_days_count() -> None:
    items = build_shipped([pr(50, "Day: new", days_ago=8), pr(51, "Away: new", days_ago=6)], NOW)
    assert [i.area for i in items] == ["Away"]


def test_capped_at_eight_newest_first() -> None:
    prs = [pr(100 + n, f"Area{n}: thing", days_ago=0.1 * (n + 1)) for n in range(12)]
    items = build_shipped(prs, NOW)
    assert len(items) == MAX_ITEMS == 8
    assert [i.area for i in items] == [f"Area{n}" for n in range(8)]


def test_deterministic_regardless_of_input_order() -> None:
    prs = [pr(60, "A: x", days_ago=2), pr(61, "B: y", days_ago=2), pr(62, "A: z", days_ago=3)]
    assert build_shipped(prs, NOW) == build_shipped(list(reversed(prs)), NOW)
