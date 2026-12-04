"""The Edition: pure story clustering and ranking (no DB, no I/O)."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

CLOSING_LINE = "That is the paper. You are done until tomorrow."
MAX_STORIES = 7
WEEKEND_MIN_AGE = timedelta(days=3)
WEEKEND_RECENT = timedelta(hours=24)

STOP_WORDS = frozenset(
    (
        "og",
        "i",
        "jeg",
        "det",
        "at",
        "en",
        "den",
        "til",
        "er",
        "som",
        "på",
        "de",
        "med",
        "han",
        "af",
        "for",
        "ikke",
        "der",
        "var",
        "mig",
        "sig",
        "men",
        "et",
        "har",
        "om",
        "vi",
        "min",
        "havde",
        "ham",
        "hun",
        "nu",
        "over",
        "da",
        "fra",
        "du",
        "ud",
        "sin",
        "dem",
        "os",
        "op",
        "man",
        "hans",
        "hvor",
        "eller",
        "hvad",
        "skal",
        "selv",
        "her",
        "alle",
        "vil",
        "blev",
        "kunne",
        "ind",
        "når",
        "være",
        "dog",
        "noget",
        "ville",
        "jo",
        "deres",
        "efter",
        "ned",
        "skulle",
        "denne",
        "end",
        "dette",
        "mit",
        "også",
        "under",
        "have",
        "dig",
        "anden",
        "hende",
        "mine",
        "alt",
        "meget",
        "sit",
        "sine",
        "vor",
        "mod",
        "disse",
        "hvis",
        "din",
        "nogle",
        "hos",
        "blive",
        "mange",
        "ad",
        "bliver",
        "hendes",
        "været",
        "thi",
        "jer",
        "sådan",
        "nye",
        "ny",
        "får",
        "fik",
        "siger",
    )
)

_TOKEN_RE = re.compile(r"[\w]+", re.UNICODE)
JACCARD_STRONG = 0.5
JACCARD_WITH_ENTITIES = 0.25
MIN_SHARED_ENTITIES = 2


@dataclass(frozen=True)
class FeedItem:
    title: str
    link: str
    outlet: str
    published_at: datetime
    local: bool = False


@dataclass(frozen=True)
class Story:
    headline: str
    outlets: tuple[str, ...]
    items: tuple[FeedItem, ...]
    first_seen: datetime
    last_seen: datetime
    local: bool


@dataclass(frozen=True)
class Edition:
    stories: tuple[Story, ...]
    closing: str
    weekend: bool


def _tokens(title: str) -> tuple[frozenset[str], frozenset[str]]:
    """Return (content tokens, capitalised named entities), lower-cased."""
    words = _TOKEN_RE.findall(title)
    tokens = {w.lower() for w in words if w.lower() not in STOP_WORDS and len(w) > 1}
    entities = {
        w.lower()
        for i, w in enumerate(words)
        if i > 0 and len(w) > 2 and w[0].isupper() and w.lower() not in STOP_WORDS
    }
    return frozenset(tokens), frozenset(entities)


def _stem(tok: str) -> str:
    return tok[:6]


def _similar(
    a: tuple[frozenset[str], frozenset[str]], b: tuple[frozenset[str], frozenset[str]]
) -> bool:
    ta = {_stem(t) for t in a[0]}
    tb = {_stem(t) for t in b[0]}
    if not ta or not tb:
        return False
    jac = len(ta & tb) / len(ta | tb)
    shared = len({_stem(e) for e in a[1]} & {_stem(e) for e in b[1]})
    if jac >= JACCARD_STRONG:
        return True
    return shared >= MIN_SHARED_ENTITIES and jac >= JACCARD_WITH_ENTITIES


def _headline(items: Iterable[FeedItem]) -> str:
    counts = Counter(i.title.strip() for i in items)
    return min(counts, key=lambda t: (-counts[t], len(t), t))


def _item_key(i: FeedItem) -> tuple[str, str, str, str]:
    return (i.title, i.outlet, i.link, i.published_at.isoformat())


def cluster_items(items: Iterable[FeedItem]) -> list[Story]:
    """Group items about the same story; order of input does not matter."""
    ordered = sorted(items, key=_item_key)
    feats = [_tokens(i.title) for i in ordered]
    parent = list(range(len(ordered)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(len(ordered)):
        for j in range(i + 1, len(ordered)):
            if _similar(feats[i], feats[j]):
                parent[find(j)] = find(i)

    groups: dict[int, list[FeedItem]] = {}
    for idx, it in enumerate(ordered):
        groups.setdefault(find(idx), []).append(it)

    stories = []
    for members in groups.values():
        times = [m.published_at for m in members]
        stories.append(
            Story(
                headline=_headline(members),
                outlets=tuple(sorted({m.outlet for m in members})),
                items=tuple(members),
                first_seen=min(times),
                last_seen=max(times),
                local=any(m.local for m in members),
            )
        )
    return stories


def _rank_key(s: Story) -> tuple[int, float, str]:
    return (-len(s.outlets), -s.last_seen.timestamp(), s.headline)


def build_edition(
    items: Iterable[FeedItem],
    now: datetime,
    *,
    weekend: bool = False,
    cap: int = MAX_STORIES,
) -> Edition:
    stories = cluster_items(items)
    if weekend:
        stories = [
            s
            for s in stories
            if now - s.first_seen >= WEEKEND_MIN_AGE and now - s.last_seen <= WEEKEND_RECENT
        ]
    ranked = sorted(stories, key=_rank_key)
    chosen = ranked[:cap]
    if cap > 0 and not any(s.local for s in chosen):
        local = next((s for s in ranked if s.local), None)
        if local is not None:
            chosen = sorted([*chosen[: cap - 1], local], key=_rank_key)
    return Edition(stories=tuple(chosen), closing=CLOSING_LINE, weekend=weekend)
