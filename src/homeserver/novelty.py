"""Rut detector: how new the last 30 days were compared with the 90 before, per domain.

A key is "new" when its normalised form does not appear in the 90 days before the 30-day window.
The index of a domain is new / distinct keys in the window. Domains with nothing in the window,
or no earlier history to compare with, are skipped. Pure functions; the weekly job that snapshots
them lives in novelty_job.py.
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta

WINDOW_DAYS = 30
PRIOR_DAYS = 90

_NON_WORD = re.compile(r"[\W_]+")
_COMBINING_ONLY = {"̈": "ä", "̊": "å"}  # kept below: Danish letters are not accents


@dataclass(frozen=True)
class DomainScore:
    new: int
    distinct: int
    index: float


def normalise_key(text: str) -> str:
    """Case, accent, punctuation and spacing insensitive key; Danish æ ø å are kept as letters."""
    kept = text.casefold().replace("å", "\x00a").replace("ø", "\x00o").replace("æ", "\x00e")
    folded = "".join(c for c in unicodedata.normalize("NFKD", kept) if not unicodedata.combining(c))
    folded = folded.replace("\x00a", "å").replace("\x00o", "ø").replace("\x00e", "æ")
    return _NON_WORD.sub(" ", folded).strip()


def score_domain(items: Iterable[tuple[date, str]], today: date) -> DomainScore | None:
    """Score one domain from (day, raw key) items; None when it cannot be judged."""
    window_start = today - timedelta(days=WINDOW_DAYS - 1)
    prior_start = window_start - timedelta(days=PRIOR_DAYS)
    window: set[str] = set()
    prior: set[str] = set()
    for day, raw in items:
        key = normalise_key(raw)
        if not key or day > today or day < prior_start:
            continue
        (window if day >= window_start else prior).add(key)
    if not window or not prior:
        return None
    new = len(window - prior)
    return DomainScore(new=new, distinct=len(window), index=new / len(window))


def novelty_scores(
    domains: Mapping[str, Iterable[tuple[date, str]]], today: date
) -> dict[str, DomainScore]:
    scores = {name: score_domain(items, today) for name, items in domains.items()}
    return {name: s for name, s in scores.items() if s is not None}


def overall_index(scores: Mapping[str, DomainScore]) -> float | None:
    """Mean index over the scored domains."""
    if not scores:
        return None
    return sum(s.index for s in scores.values()) / len(scores)


def stalest_domain(scores: Mapping[str, DomainScore]) -> str | None:
    """The domain with the lowest index; ties go to the one with more items, then by name."""
    if not scores:
        return None
    return min(scores, key=lambda n: (scores[n].index, -scores[n].distinct, n))
