"""Search query: full-text first (Danish, unaccented, websearch syntax), trigram typo fallback.

The query text only ever travels as a bound parameter, and `websearch_to_tsquery` accepts any
input, so tsquery syntax characters in `q` are harmless. Snippets are HTML-safe: the text is
escaped and only the matched words are wrapped in `<mark>`.
"""

import html
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

MIN_QUERY_LENGTH = 2
MAX_QUERY_LENGTH = 200
DEFAULT_LIMIT = 20
MAX_LIMIT = 100
FEW_HITS = 3  # fewer full-text hits than this adds the typo-tolerant trigram matches
SIMILARITY = 0.4  # word_similarity threshold for the fuzzy fallback

_START, _STOP = "\x02", "\x03"  # never in the text, swapped for <mark> after escaping
_HEADLINE = f"StartSel={_START}, StopSel={_STOP}, MaxWords=24, MinWords=8, MaxFragments=1"

_SQL = text(
    """
WITH q AS (
  SELECT immutable_unaccent(lower(:q)) AS plain,
         websearch_to_tsquery('danish', immutable_unaccent(:q)) AS ts,
         websearch_to_tsquery('danish', :q) AS ts_raw
), hits AS (
  SELECT s.id, s.source, s.ref, s.title, s.body, s.day, s.url_hint,
         (s.tsv @@ q.ts) AS exact,
         ts_rank_cd(s.tsv, q.ts) AS rank,
         word_similarity(q.plain, immutable_unaccent(lower(s.title))) AS sim
  FROM search_index s, q
  WHERE (CAST(:source AS text) IS NULL OR s.source = :source)
    AND (s.tsv @@ q.ts
         OR (CAST(:fuzzy AS boolean)
             AND word_similarity(q.plain, immutable_unaccent(lower(s.title))) >= :sim))
), ranked AS (
  SELECT hits.*, row_number() OVER (
           PARTITION BY source
           ORDER BY day DESC NULLS LAST, exact DESC, rank DESC, sim DESC, id DESC) AS pos,
         count(*) OVER (PARTITION BY source) AS source_total
  FROM hits
)
SELECT r.source, r.ref, r.title, r.day, r.url_hint, r.source_total, r.exact,
       ts_headline('danish', r.title || ' ' || r.body, q.ts_raw, :opts) AS head_raw,
       ts_headline('danish', immutable_unaccent(r.title || ' ' || r.body), q.ts,
                   :opts) AS head_plain,
       r.title || ' ' || r.body AS plain_text
FROM ranked r, q
WHERE r.pos <= :limit
ORDER BY r.source, r.pos
"""
)


def _snippet(head_raw: str, head_plain: str, full: str) -> str:
    """The raw-text highlight when it matched (keeps æøå), else the unaccented one, else the
    start of the text."""
    for candidate in (head_raw, head_plain):
        if _START in candidate:
            chosen = candidate
            break
    else:
        chosen = full[:160]
    return html.escape(chosen).replace(_START, "<mark>").replace(_STOP, "</mark>")


def _empty(q: str) -> dict[str, Any]:
    return {"query": q, "total": 0, "groups": []}


def search(
    session: Session, q: str, source: str | None = None, limit: int = DEFAULT_LIMIT
) -> dict[str, Any]:
    """Results grouped by source (best-ranked group first), newest first inside a group.

    `limit` counts per source. A blank or one-character `q` gives an empty result.
    """
    q = q.strip()[:MAX_QUERY_LENGTH]
    if len(q) < MIN_QUERY_LENGTH:
        return _empty(q)
    limit = max(1, min(limit, MAX_LIMIT))
    source = (source or "").strip() or None
    params = {"q": q, "source": source, "limit": limit, "sim": SIMILARITY, "opts": _HEADLINE}
    rows = session.execute(_SQL, {**params, "fuzzy": False}).all()
    if sum(1 for r in rows if r.exact) < FEW_HITS:
        rows = session.execute(_SQL, {**params, "fuzzy": True}).all()
    groups: dict[str, list[dict[str, Any]]] = {}
    totals: dict[str, int] = {}
    for r in rows:
        day: date | None = r.day
        groups.setdefault(r.source, []).append(
            {
                "ref": r.ref,
                "title": r.title,
                "snippet": _snippet(r.head_raw, r.head_plain, r.plain_text),
                "day": day.isoformat() if day else None,
                "page": r.url_hint,
            }
        )
        totals[r.source] = int(r.source_total)
    return {
        "query": q,
        "total": sum(totals.values()),
        "groups": [
            {"source": s, "total": totals[s], "results": results} for s, results in groups.items()
        ],
    }
