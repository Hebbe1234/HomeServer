"""Ark link helper: find the local Kiwix (offline Wikipedia) article for a title.

`ark_link` asks kiwix-serve's suggest endpoint and returns an article URL or None. It never raises:
Kiwix being down, slow or answering garbage is just "no link". Hits and genuine misses are cached
in memory for 24 hours; failures are not cached so a restart of Kiwix heals at once. With no base
URL (Ark off) nothing touches the network.
"""

import re
import threading
import time
import unicodedata
from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any
from urllib.parse import quote

import httpx

from homeserver.sources.base import Record

TIMEOUT_SECONDS = 3.0
ARK_OLD_ZIM_DAYS = 90
CACHE_SECONDS = 24 * 3600
MAX_CACHE_ENTRIES = 2000

COOLDOWN_SECONDS = 60

_cache: dict[tuple[str, str, str], tuple[float, str | None]] = {}
_down_until: dict[str, float] = {}
_lock = threading.Lock()


def _now() -> float:
    return time.monotonic()


def clear_cache() -> None:
    with _lock:
        _cache.clear()
        _down_until.clear()


def book_for(lang: str) -> str:
    """The kiwix book name for a language (matches the default ARK_ZIMS in docs/ark.md)."""
    return f"wikipedia_{lang}_all_maxi"


def normalise(title: str) -> str:
    """Case-folded, NFKC, punctuation-light form used to compare titles."""
    text = unicodedata.normalize("NFKC", title).replace("_", " ").casefold()
    return re.sub(r"\s+", " ", text).strip()


def _pick(entries: list[Any], query: str) -> str | None:
    """The path of the matching article: an exact title first, then the top suggestion only when
    its normalised title equals the normalised query. Pattern rows are skipped."""
    articles = [
        e
        for e in entries
        if isinstance(e, dict)
        and e.get("kind", "path") == "path"
        and isinstance(e.get("path"), str)
        and e["path"]
        and isinstance(e.get("value", e.get("label")), str)
    ]
    wanted = query.strip().casefold()
    for entry in articles:
        if str(entry.get("value", entry.get("label"))).strip().casefold() == wanted:
            return str(entry["path"])
    if articles and normalise(str(articles[0].get("value", articles[0].get("label")))) == normalise(
        query
    ):
        return str(articles[0]["path"])
    return None


def ark_link(base_url: str | None, title: str, lang: str = "da") -> str | None:
    base = (base_url or "").strip().rstrip("/")
    query = title.strip()
    if not base or not query:
        return None
    key = (base, normalise(query), lang)
    now = _now()
    with _lock:
        hit = _cache.get(key)
    if hit is not None and hit[0] > now:
        return hit[1]
    if _down_until.get(base, 0.0) > now:
        return None  # Kiwix failed a moment ago: do not stall a request path on it again
    book = book_for(lang)
    try:
        response = httpx.get(
            f"{base}/suggest",
            params={"content": book, "term": query},
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        entries = response.json()
    except (httpx.HTTPError, ValueError):
        _down_until[base] = now + COOLDOWN_SECONDS
        return None
    if not isinstance(entries, list):
        return None
    path = _pick(entries, query)
    url = f"{base}/content/{book}/{quote(path)}" if path else None
    with _lock:
        if len(_cache) >= MAX_CACHE_ENTRIES:
            _cache.clear()
        _cache[key] = (now + CACHE_SECONDS, url)
    return url


def old_zim_notes(books: Sequence[Record], today: date) -> list[str]:
    """Source-status notes for the latest `ark` book records whose zim is over 90 days old."""
    latest: dict[str, Record] = {}
    for r in books:
        if r.kind == "book" and (
            r.external_id not in latest or r.observed_at > latest[r.external_id].observed_at
        ):
            latest[r.external_id] = r
    notes: list[str] = []
    for r in sorted(latest.values(), key=lambda r: r.external_id):
        try:
            zim = date.fromisoformat(str(r.payload["zim_date"]))
        except (KeyError, ValueError):
            continue
        if today - zim > timedelta(days=ARK_OLD_ZIM_DAYS):
            notes.append(f"zim older than {ARK_OLD_ZIM_DAYS} days: {r.payload.get('name')} ({zim})")
    return notes
