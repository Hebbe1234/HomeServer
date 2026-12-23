"""Taste ledger: how the owner has treated `idea` issues, tagged by theme (pure functions).

Outcomes: approved (agent-generated label removed or the issue was completed), rejected (closed as
not planned or labelled wontfix/rejected), parked (label `parked`), waiting (still agent-generated).
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

Outcome = Literal["approved", "rejected", "parked", "waiting"]

MIN_SAMPLES = 3
QUOTE_LIMIT = 200

THEME_KEYWORDS: dict[str, tuple[str, ...]] = {
    "weather": ("weather", "rain", "forecast", "wind", "temperature", "snow", "sunrise", "light"),
    "money": ("budget", "ynab", "money", "spend", "price", "fuel", "electricity", "cost"),
    "health": ("sleep", "garmin", "health", "steps", "heart", "welfare", "run", "strava"),
    "calendar": ("calendar", "event", "gcal", "schedule", "birthday", "holiday", "week"),
    "tasks": ("todoist", "task", "todo", "goal", "habit", "rhythm"),
    "media": ("film", "movie", "book", "podcast", "music", "letterboxd", "reading", "radarr"),
    "home": ("home", "network", "server", "router", "device", "energy"),
    "travel": ("commute", "train", "route", "trip", "travel", "transit"),
    "brief": ("brief", "digest", "summary", "review", "edition", "news"),
    "dashboard": ("ui", "screen", "dashboard", "grafana", "tablet", "panel", "widget"),
    "admin": ("agent", "claude", "mcp", "cron", "deploy", "ci", "admin", "token"),
}


@dataclass(frozen=True)
class TasteIssue:
    number: int
    title: str
    body: str
    state: str
    state_reason: str | None
    labels: list[str]
    created_at: datetime
    closed_at: datetime | None
    owner_quote: str | None


@dataclass(frozen=True)
class TasteRow:
    themes: list[str]
    outcome: str
    struck: bool


@dataclass(frozen=True)
class ThemeStat:
    theme: str
    approved: int
    rejected: int
    parked: int
    waiting: int
    approval_rate: float | None
    too_few: bool


def classify_outcome(issue: TasteIssue) -> Outcome:
    labels = {label.lower() for label in issue.labels}
    if issue.state == "closed":
        if issue.state_reason == "not_planned" or labels & {"wontfix", "rejected"}:
            return "rejected"
        return "approved"
    if "parked" in labels:
        return "parked"
    if "agent-generated" in labels:
        return "waiting"
    return "approved"


def decided_at(issue: TasteIssue) -> datetime | None:
    return issue.closed_at if issue.state == "closed" else None


def days_waited(issue: TasteIssue, now: datetime) -> int:
    end = decided_at(issue) or now
    return max(0, (end - issue.created_at).days)


def tag_themes(title: str, body: str) -> list[str]:
    """Sorted theme names whose keywords appear as whole words; `other` when none match."""
    words = set(_words(f"{title} {body}"))
    found = sorted(t for t, kws in THEME_KEYWORDS.items() if words & set(kws))
    return found or ["other"]


def _words(text: str) -> list[str]:
    out: list[str] = []
    word = ""
    for ch in text.lower():
        if ch.isalnum():
            word += ch
        elif word:
            out.append(word)
            word = ""
    if word:
        out.append(word)
    return out


def trim_quote(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= QUOTE_LIMIT else text[: QUOTE_LIMIT - 1].rstrip() + "…"


REASONS = (
    "not-for-me",
    "too-creepy",
    "too-big",
    "already-have-it",
    "later",
    "wrong-tone",
    "delight",
    "utility",
    "reliability",
)
_REASON_LINE = re.compile(r"(?:^|\s)reason:\s*([a-z]+(?:-[a-z]+)*)", re.IGNORECASE)


def parse_reason(text: str | None) -> str | None:
    """The reason chip (`reason: too-creepy`) in an owner comment, if it is a known one."""
    if not text:
        return None
    found = _REASON_LINE.findall(text)
    reason = found[-1].lower() if found else None
    return reason if reason in REASONS else None


def theme_stats(rows: Iterable[TasteRow]) -> list[ThemeStat]:
    """Per-theme counts and approval rate (approved over approved+rejected); struck rows skipped."""
    counts: dict[str, dict[str, int]] = {}
    for row in rows:
        if row.struck:
            continue
        for theme in row.themes:
            bucket = counts.setdefault(
                theme, {"approved": 0, "rejected": 0, "parked": 0, "waiting": 0}
            )
            if row.outcome in bucket:
                bucket[row.outcome] += 1
    out: list[ThemeStat] = []
    for theme in sorted(counts):
        c = counts[theme]
        decided = c["approved"] + c["rejected"]
        out.append(
            ThemeStat(
                theme=theme,
                approved=c["approved"],
                rejected=c["rejected"],
                parked=c["parked"],
                waiting=c["waiting"],
                approval_rate=c["approved"] / decided if decided else None,
                too_few=sum(c.values()) < MIN_SAMPLES,
            )
        )
    return out


MD_CAP_BYTES = 6000
MD_PER_THEME = 5


@dataclass(frozen=True)
class TasteDecision:
    issue_number: int
    title: str
    outcome: str
    themes: list[str]
    days_waited: int
    owner_quote: str | None
    sort_at: datetime
    used: str = "-"  # idea autopsy verdict: keep | unused | too_early | -


def render_taste_md(stats: list[ThemeStat], decisions: list[TasteDecision]) -> str:
    """Short markdown for the ideas/breakdown agents: a section per theme, notable decisions.

    Notable = decided (not waiting). Newest first, at most MD_PER_THEME per theme; the whole text
    is cut at line boundaries to stay within MD_CAP_BYTES. Callers pass only non-struck rows.
    """
    if not stats:
        return "# Taste ledger\n\nno data yet\n"
    lines = ["# Taste ledger", ""]
    ordered = sorted(decisions, key=lambda d: d.sort_at, reverse=True)
    for stat in stats:
        rate = "n/a" if stat.approval_rate is None else f"{round(stat.approval_rate * 100)}%"
        few = " (too few samples)" if stat.too_few else ""
        lines.append(f"## {stat.theme}")
        lines.append(
            f"approved {stat.approved}, rejected {stat.rejected}, parked {stat.parked}, "
            f"waiting {stat.waiting}; approval {rate}{few}"
        )
        notable = [d for d in ordered if stat.theme in d.themes and d.outcome != "waiting"]
        reasons = Counter(r for d in notable if (r := parse_reason(d.owner_quote)))
        if reasons:
            counted = ", ".join(
                f"{name} {n}" for name, n in sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))
            )
            lines.append(f"reasons: {counted}")
        for d in notable[:MD_PER_THEME]:
            quote = f' - "{trim_quote(d.owner_quote)}"' if d.owner_quote else ""
            used = f" [used: {d.used}]" if d.outcome == "approved" else ""
            lines.append(
                f"- #{d.issue_number} {d.outcome} after {d.days_waited}d: {d.title}{used}{quote}"
            )
        lines.append("")
    out = ""
    for line in lines:
        if len((out + line + "\n").encode()) > MD_CAP_BYTES:
            break
        out += line + "\n"
    return out
