"""Weekly-review line for the company ledger and the quiet-stretch nudge (numbers only).

Pure functions over the stored weekly counts. No guest identities or MACs ever appear: only the
owner's own counts, weekday names and (for the nudge) a person from the owner's Circle.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median

from sqlalchemy import select

from homeserver.circle import get_circle, weeks_label
from homeserver.company_job import WINDOW_WEEKS, has_network_history
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.store.models import CompanyDayRow, CompanyWeekRow
from homeserver.store.repo import Repository

MIN_WEEKS = 3  # fewer weeks of history hide the line
QUIET_WEEKS = 3  # weeks below the median in a row before the nudge
COOLDOWN_WEEKS = 4  # the nudge is not repeated within this many weeks
SOCIAL_WEEKDAYS = (3, 4, 5)  # Thursday to Saturday are the evenings worth naming


def _num(value: float) -> str:
    return str(int(value)) if value == int(value) else f"{value:.1f}"


def _names(days: list[date]) -> str:
    names = [d.strftime("%A") for d in days]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def company_line(
    counts: Sequence[int], taken: Sequence[date], week_start: date, today: date
) -> str | None:
    """`counts`: evenings with company per week, oldest first, ending with the reviewed week.

    `taken`: days of the reviewed week that had company. None with under three weeks of history.
    """
    if len(counts) < MIN_WEEKS:
        return None
    n = counts[-1]
    line = (
        f"{n} evening{'' if n == 1 else 's'} with company this week, "
        f"your {len(counts)}-week median is {_num(median(counts))}"
    )
    week_end = week_start + timedelta(days=6)
    empty = [
        d for d in (week_start + timedelta(days=i) for i in SOCIAL_WEEKDAYS) if d not in set(taken)
    ]
    if not empty:
        return line + "."
    still = "is still" if len(empty) == 1 else "are still"
    verb = "stayed" if week_end < today else still
    return f"{line}; {_names(empty)} {verb} empty."


def quiet_streak(counts: Sequence[int]) -> int:
    """Weeks in a row, ending with the latest, whose count is below the median of `counts`."""
    if not counts:
        return 0
    m = median(counts)
    streak = 0
    for c in reversed(counts):
        if c >= m:
            break
        streak += 1
    return streak


def nudge_due(streak: int) -> bool:
    """Once when the stretch reaches three weeks, again only after the four-week cool-down.

    Stateless: the same stretch always gives the same answer for a given week.
    """
    return streak >= QUIET_WEEKS and (streak - QUIET_WEEKS) % COOLDOWN_WEEKS == 0


@dataclass(frozen=True)
class CompanyReview:
    line: str | None = None
    nudge: str | None = None


def review_company(
    repo: Repository, settings: Settings, clock: Clock, week_start: date, today: date
) -> CompanyReview:
    """The reviewed week's line and (at most) one nudge; empty when status is unknown."""
    if not has_network_history(repo):
        return CompanyReview()
    rows = list(
        repo.session.scalars(
            select(CompanyWeekRow)
            .where(CompanyWeekRow.week_start <= week_start)
            .order_by(CompanyWeekRow.week_start.desc())
            .limit(WINDOW_WEEKS)
        )
    )
    if not rows or rows[0].week_start != week_start:
        return CompanyReview()
    counts = [r.evenings_with_company for r in reversed(rows)]
    taken = list(
        repo.session.scalars(
            select(CompanyDayRow.day).where(
                CompanyDayRow.day >= week_start,
                CompanyDayRow.day < week_start + timedelta(days=7),
                CompanyDayRow.evening_with_company.is_(True),
            )
        )
    )
    line = company_line(counts, taken, week_start, today)
    if line is None:
        return CompanyReview()
    streak = quiet_streak(counts)
    nudge = None
    if nudge_due(streak):
        entries = get_circle(repo, settings, clock, min_ratio=None)
        if entries:
            e = max(entries, key=lambda x: (today - x.last_seen).days)
            nudge = (
                f"Quiet stretch: {streak} weeks in a row with less company than your median. "
                f"{e.name} was last seen {weeks_label((today - e.last_seen).days)} weeks ago."
            )
    return CompanyReview(line, nudge)
