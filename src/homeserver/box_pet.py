"""Box pet: the home server's health shown as a small creature with a mood.

Four meters, each ok or low with a reason:

* fed    - the newest backup is under FED_MAX_BACKUP_HOURS (26 h) old (none found is low).
* rested - CPU and RAM have headroom: load per core at most RESTED_MAX_LOAD_PER_CORE (1.0) and at
  least RESTED_MIN_MEMORY_PERCENT (15 %) of memory available.
* clean  - no failed systemd units and every disk below CLEAN_MAX_DISK_PERCENT (70 %).
* well   - no stale source and fresh host metrics.

The mood is the worst low meter: unwell (well) > hungry (fed) > dirty (clean) > sleepy (rested);
all meters ok gives happy. Every mood maps to exactly one cause line, "<mood>: <reason>", and when
more than one meter is low the line also names the others. Without any host metrics the mood is
unknown (neutral, not an error). A meter whose input is missing is unknown and never counts as
low. The pet never dies; the worst state is unwell.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

FED_MAX_BACKUP_HOURS = 26.0
RESTED_MAX_LOAD_PER_CORE = 1.0
RESTED_MIN_MEMORY_PERCENT = 15.0
CLEAN_MAX_DISK_PERCENT = 70.0

Mood = Literal["happy", "sleepy", "hungry", "dirty", "unwell", "unknown"]
MeterName = Literal["fed", "rested", "clean", "well"]

# worst first
SEVERITY: tuple[MeterName, ...] = ("well", "fed", "clean", "rested")
MOOD_OF: dict[MeterName, Mood] = {
    "well": "unwell",
    "fed": "hungry",
    "clean": "dirty",
    "rested": "sleepy",
}


@dataclass(frozen=True)
class Signals:
    """Raw readings; None means not known."""

    have_metrics: bool
    backup_age_hours: float | None = None
    backup_missing: bool = False  # a backup is expected but none was found
    load_per_core: float | None = None
    memory_available_percent: float | None = None
    failed_units: int | None = None
    max_disk_percent: float | None = None
    metrics_stale: bool = False
    stale_sources: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Meter:
    name: MeterName
    ok: bool | None  # None: unknown
    reason: str | None  # why it is low, None when ok or unknown


@dataclass(frozen=True)
class BoxPet:
    mood: Mood
    cause: str | None
    meters: list[Meter]


def _age(hours: float) -> str:
    if hours >= 48:
        return f"{hours / 24:.0f} days old"
    return f"{hours:.0f} h old"


def _fed(s: Signals) -> Meter:
    if s.backup_missing:
        return Meter("fed", False, "no backup found")
    if s.backup_age_hours is None:
        return Meter("fed", None, None)
    if s.backup_age_hours > FED_MAX_BACKUP_HOURS:
        return Meter("fed", False, f"backup {_age(s.backup_age_hours)}")
    return Meter("fed", True, None)


def _rested(s: Signals) -> Meter:
    if s.load_per_core is not None and s.load_per_core > RESTED_MAX_LOAD_PER_CORE:
        return Meter("rested", False, f"CPU load {s.load_per_core:.1f} per core")
    mem = s.memory_available_percent
    if mem is not None and mem < RESTED_MIN_MEMORY_PERCENT:
        return Meter("rested", False, f"only {mem:.0f}% memory free")
    if s.load_per_core is None and mem is None:
        return Meter("rested", None, None)
    return Meter("rested", True, None)


def _clean(s: Signals) -> Meter:
    if s.failed_units:
        noun = "unit" if s.failed_units == 1 else "units"
        return Meter("clean", False, f"{s.failed_units} failed systemd {noun}")
    if s.max_disk_percent is not None and s.max_disk_percent >= CLEAN_MAX_DISK_PERCENT:
        return Meter("clean", False, f"disk {s.max_disk_percent:.0f}% full")
    if s.failed_units is None and s.max_disk_percent is None:
        return Meter("clean", None, None)
    return Meter("clean", True, None)


def _well(s: Signals) -> Meter:
    if s.metrics_stale:
        return Meter("well", False, "server metrics are stale")
    if s.stale_sources:
        shown = sorted(s.stale_sources)
        names = ", ".join(shown[:3])
        if len(shown) > 3:
            names += f" and {len(shown) - 3} more"
        noun = "source" if len(s.stale_sources) == 1 else "sources"
        return Meter("well", False, f"stale {noun}: {names}")
    return Meter("well", True, None)


def box_pet(signals: Signals) -> BoxPet:
    """Meters and the mood with its cause for the given readings."""
    if not signals.have_metrics:
        meters = [
            Meter("fed", None, None),
            Meter("rested", None, None),
            Meter("clean", None, None),
            Meter("well", None, None),
        ]
        return BoxPet("unknown", "unknown: no server metrics yet", meters)
    by_name = {
        "fed": _fed(signals),
        "rested": _rested(signals),
        "clean": _clean(signals),
        "well": _well(signals),
    }
    low = [by_name[n] for n in SEVERITY if by_name[n].ok is False]
    meters = [by_name[n] for n in ("fed", "rested", "clean", "well")]
    if not low:
        return BoxPet("happy", None, meters)
    worst = low[0]
    mood = MOOD_OF[worst.name]
    cause = f"{mood}: {worst.reason}"
    if len(low) > 1:
        others = ", ".join(f"{MOOD_OF[m.name]} ({m.reason})" for m in low[1:])
        cause += f"; also {others}"
    return BoxPet(mood, cause, meters)


# streak length -> accessory unlocked at that many healthy days in a row
ACCESSORIES: tuple[tuple[int, str], ...] = (
    (3, "scarf"),
    (7, "hat"),
    (14, "glasses"),
    (30, "crown"),
)


@dataclass(frozen=True)
class StreakInfo:
    streak: int
    longest: int
    accessories: list[str]


def streak_and_accessories(days: Iterable[tuple[date, bool]], today: date) -> StreakInfo:
    """Current and longest run of healthy days, and the accessories the current run has earned.

    The current run ends at today if today has a row, else at yesterday (the day job stores a
    day at its end); an older last row means the run is over. A day without a row or a day that
    was not healthy breaks a run. A sick day resets the streak, never the longest.
    """
    rows = list(days)
    healthy = {d for d, ok in rows if ok}
    longest = run = 0
    previous: date | None = None
    for d in sorted(healthy):
        run = run + 1 if previous is not None and d - previous == timedelta(days=1) else 1
        longest = max(longest, run)
        previous = d
    end = today if any(d == today for d, _ in rows) else today - timedelta(days=1)
    streak = 0
    while end - timedelta(days=streak) in healthy:
        streak += 1
    return StreakInfo(streak, longest, [name for need, name in ACCESSORIES if streak >= need])
