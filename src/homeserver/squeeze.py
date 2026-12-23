"""Squeeze gauge: which thing is squeezing the box, and the one cheapest fix (#1533).

`top_squeezer` is pure (fed pressure records and the latest Docker ledger as plain data);
`get_squeeze` gathers them from the store. Only numbers and container names are used, never
command lines or paths.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.sources.base import Record
from homeserver.store.repo import Repository

SOURCE = "squeeze"
PRESSURE_KIND = "pressure"
LEDGER_KIND = "docker_ledger"
TREND_DAYS = 7
GB = 1_000_000_000
FRESH_FOR = timedelta(hours=3)  # newest pressure sample older than this: no swap verdict

Kind = Literal["swap", "container", "build_cache", "agents"]


@dataclass(frozen=True)
class Thresholds:
    swap_hours: int = 6
    swap_pct: int = 80
    cache_cap_gb: int = 10  # 0 disables the build cache rule
    container_pct: int = 90
    agent_share_pct: int = 50

    @classmethod
    def from_settings(cls, s: Settings) -> "Thresholds":
        return cls(
            s.squeeze_swap_hours,
            s.squeeze_swap_pct,
            s.build_cache_cap_gb,
            s.squeeze_container_pct,
            s.squeeze_agent_share_pct,
        )


@dataclass(frozen=True)
class Squeezer:
    kind: Kind
    name: str  # "swap", "build cache", a container name or "agents"
    detail: str
    fix: str

    @property
    def text(self) -> str:
        return f"{self.detail}; cheapest fix: {self.fix}"


def _num(value: Any) -> float | None:
    return value if isinstance(value, int | float) and not isinstance(value, bool) else None


def swap_pct(payload: Mapping[str, Any]) -> float | None:
    total, used = _num(payload.get("swap_total_bytes")), _num(payload.get("swap_used_bytes"))
    if total is None or used is None or total <= 0:
        return None
    return round(used / total * 100, 1)


def _containers(ledger: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    raw = (ledger or {}).get("containers")
    return [c for c in raw if isinstance(c, dict)] if isinstance(raw, list) else []


def _agent_share(latest: Mapping[str, Any], ledger: Mapping[str, Any] | None) -> float | None:
    """Agent RSS as a share of agent plus tracked container memory; None without a ledger."""
    rss = _num(latest.get("claude_rss_bytes"))
    tracked = sum(_num(c.get("mem_bytes")) or 0 for c in _containers(ledger))
    if rss is None or rss <= 0 or tracked <= 0:
        return None
    return round(rss / (rss + tracked) * 100, 1)


def _swap_high_for(records: Sequence[Record], now: datetime, t: Thresholds) -> float | None:
    """Latest swap % when swap has stayed at or above the threshold for `swap_hours`, else None."""
    ordered = sorted((r for r in records if r.observed_at <= now), key=lambda r: r.observed_at)
    if not ordered or now - ordered[-1].observed_at > FRESH_FOR:
        return None
    run_start: datetime | None = None
    for r in reversed(ordered):
        pct = swap_pct(r.payload)
        if pct is None or pct < t.swap_pct:
            break
        run_start = r.observed_at
    if run_start is None or ordered[-1].observed_at - run_start < timedelta(hours=t.swap_hours):
        return None
    return swap_pct(ordered[-1].payload)


def _biggest_container(ledger: Mapping[str, Any] | None) -> str | None:
    named = [c for c in _containers(ledger) if isinstance(c.get("name"), str)]
    if not named:
        return None
    return str(max(named, key=lambda c: _num(c.get("mem_bytes")) or 0)["name"])


def top_squeezer(
    pressure_records: Sequence[Record],
    ledger: Mapping[str, Any] | None,
    thresholds: Thresholds | None = None,
    now: datetime | None = None,
) -> Squeezer | None:
    """The worst offender and its cheapest fix; None on a healthy box.

    Order: swap high for `swap_hours`, a container above `container_pct` of its memory limit,
    build cache above the cap, agents holding `agent_share_pct` of tracked memory while swap is
    at the threshold. `now` defaults to the newest pressure sample.
    """
    t = thresholds or Thresholds()
    if now is None:
        now = max((r.observed_at for r in pressure_records), default=None)
    ordered = sorted(pressure_records, key=lambda r: r.observed_at)
    latest = ordered[-1].payload if ordered else {}
    share = _agent_share(latest, ledger)

    if now is not None and (high := _swap_high_for(pressure_records, now, t)) is not None:
        agents_heavy = share is not None and share >= t.agent_share_pct
        biggest = _biggest_container(ledger)
        if agents_heavy:
            fix = "fewer parallel agents"
        elif biggest is not None:
            fix = f"trim {biggest} limit"
        else:
            fix = "trim a container limit"
        detail = f"swap above {t.swap_pct}% for {t.swap_hours} h (now {high:.0f}%)"
        return Squeezer("swap", "swap", detail, fix)

    worst: tuple[float, str] | None = None
    for c in _containers(ledger):
        used, limit, name = _num(c.get("mem_bytes")), _num(c.get("mem_limit_bytes")), c.get("name")
        if used is None or limit is None or limit <= 0 or not isinstance(name, str):
            continue
        pct = used / limit * 100
        if pct > t.container_pct and (worst is None or pct > worst[0]):
            worst = (pct, name)
    if worst is not None:
        return Squeezer(
            "container",
            worst[1],
            f"{worst[1]} uses {worst[0]:.0f}% of its memory limit",
            f"trim {worst[1]} usage or raise its limit",
        )

    cache = _num((ledger or {}).get("build_cache_bytes"))
    if t.cache_cap_gb > 0 and cache is not None and cache > t.cache_cap_gb * GB:
        return Squeezer(
            "build_cache",
            "build cache",
            f"build cache {cache / GB:.1f} GB, cap {t.cache_cap_gb} GB",
            "prune build cache",
        )

    latest_swap = swap_pct(latest)
    if (
        share is not None
        and share >= t.agent_share_pct
        and latest_swap is not None
        and latest_swap >= t.swap_pct
    ):
        return Squeezer(
            "agents",
            "agents",
            f"agents hold {share:.0f}% of tracked memory while swap is at {latest_swap:.0f}%",
            "fewer parallel agents",
        )
    return None


@dataclass(frozen=True)
class SqueezeTrendDay:
    day: str
    swap_pct_max: float | None
    build_cache_bytes: int | None


@dataclass(frozen=True)
class Squeeze:
    sampled_at: datetime | None
    pressure: dict[str, Any] | None  # numbers of the newest sample
    ledger: dict[str, Any] | None  # numbers and container names of the newest ledger
    trend: list[SqueezeTrendDay]
    verdict: Squeezer | None


def _ledger_payload(records: Sequence[Record]) -> dict[str, Any] | None:
    return max(records, key=lambda r: r.observed_at).payload if records else None


def squeezer_at(
    pressure: Sequence[Record], ledgers: Sequence[Record], at: datetime, t: Thresholds
) -> Squeezer | None:
    """The verdict as it stood at `at` (records observed after it are ignored)."""
    seen = [r for r in pressure if r.observed_at <= at]
    return top_squeezer(seen, _ledger_payload([r for r in ledgers if r.observed_at <= at]), t, at)


def load_records(repo: Repository, now: datetime) -> tuple[list[Record], list[Record]]:
    since = now - timedelta(days=TREND_DAYS + 1)
    return (
        repo.list_records(SOURCE, PRESSURE_KIND, since=since),
        repo.list_records(SOURCE, LEDGER_KIND, since=since),
    )


def _trend(
    pressure: Sequence[Record], ledgers: Sequence[Record], now: datetime
) -> list[SqueezeTrendDay]:
    days = [(now - timedelta(days=i)).date() for i in range(TREND_DAYS - 1, -1, -1)]
    out: list[SqueezeTrendDay] = []
    for d in days:
        pcts = [
            p
            for r in pressure
            if r.observed_at.date() == d
            if (p := swap_pct(r.payload)) is not None
        ]
        day_ledgers = [r for r in ledgers if r.observed_at.date() == d]
        cache = _num((_ledger_payload(day_ledgers) or {}).get("build_cache_bytes"))
        out.append(
            SqueezeTrendDay(
                d.isoformat(),
                max(pcts) if pcts else None,
                int(cache) if cache is not None else None,
            )
        )
    return out


def get_squeeze(repo: Repository, settings: Settings, clock: Clock) -> Squeeze:
    now = clock.now()
    pressure, ledgers = load_records(repo, now)
    t = Thresholds.from_settings(settings)
    newest = max(pressure, key=lambda r: r.observed_at) if pressure else None
    return Squeeze(
        newest.observed_at if newest else None,
        dict(newest.payload) if newest else None,
        _ledger_payload(ledgers),
        _trend(pressure, ledgers, now),
        squeezer_at(pressure, ledgers, now, t),
    )


def new_squeezer(
    repo: Repository, settings: Settings, now: datetime, since: datetime
) -> Squeezer | None:
    """The current verdict when it was not already the verdict at `since` (else None)."""
    pressure, ledgers = load_records(repo, now)
    t = Thresholds.from_settings(settings)
    current = squeezer_at(pressure, ledgers, now, t)
    if current is None:
        return None
    before = squeezer_at(pressure, ledgers, since, t)
    return None if before is not None and before.kind == current.kind else current
