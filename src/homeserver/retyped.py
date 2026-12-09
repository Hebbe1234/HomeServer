"""Retyped (#1080): find instructions the owner keeps typing, by token similarity.

Pure: takes already extracted prompts, touches no files and no model. Prompts are
normalised into token sets and greedily clustered by Jaccard similarity; a cluster
is a candidate pattern when it has enough occurrences in enough distinct ISO weeks
inside the window. The fingerprint comes from the cluster's earliest prompt, so
adding a later occurrence never changes it.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from homeserver.sources.claude_usage.prompts import normalise

WINDOW_DAYS = 28
MIN_TOKENS = 4
MIN_SIMILARITY = 0.6
MIN_COUNT = 3
MIN_WEEKS = 3
MAX_QUOTE = 120
QUOTES = 2


@dataclass(frozen=True, slots=True)
class Pattern:
    fingerprint: str
    count: int
    first_seen: datetime
    last_seen: datetime
    quotes: tuple[str, ...]


@dataclass(slots=True)
class _Cluster:
    tokens: frozenset[str]  # the earliest member's token set (the representative)
    members: list[tuple[datetime, str]]


def _jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    return len(a & b) / len(a | b)


def _quote(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_QUOTE else text[: MAX_QUOTE - 1] + "…"


def find_patterns(prompts: Iterable[tuple[datetime, str, str]], now: datetime) -> list[Pattern]:
    """Cluster (timestamp, session, text) prompts and return the recurring ones."""
    start = now - timedelta(days=WINDOW_DAYS)
    items: list[tuple[datetime, str, frozenset[str]]] = []
    for ts, _session, text in prompts:
        if not start <= ts <= now:
            continue
        tokens = frozenset(normalise(text))
        if len(tokens) >= MIN_TOKENS:
            items.append((ts, text, tokens))
    items.sort(key=lambda i: (i[0], i[1]))

    clusters: list[_Cluster] = []
    for ts, text, tokens in items:
        for c in clusters:
            if _jaccard(c.tokens, tokens) >= MIN_SIMILARITY:
                c.members.append((ts, text))
                break
        else:
            clusters.append(_Cluster(tokens, [(ts, text)]))

    out: list[Pattern] = []
    for c in clusters:
        weeks = {ts.isocalendar()[:2] for ts, _ in c.members}
        if len(c.members) < MIN_COUNT or len(weeks) < MIN_WEEKS:
            continue
        distinct = sorted({_quote(t) for _, t in c.members}, key=lambda q: (len(q), q))
        fp = hashlib.sha256(" ".join(sorted(c.tokens)).encode()).hexdigest()[:16]
        out.append(
            Pattern(
                fingerprint=fp,
                count=len(c.members),
                first_seen=c.members[0][0],
                last_seen=c.members[-1][0],
                quotes=tuple(distinct[:QUOTES]),
            )
        )
    out.sort(key=lambda p: (-p.count, p.fingerprint))
    return out
