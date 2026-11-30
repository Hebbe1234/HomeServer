"""Sky tonight: is there an aurora (or just a clear starry sky) worth stepping out for?

Everything is computed locally. Sun and moon use low-precision almanac formulas (good to a
fraction of a degree, so rise/set times are right to a few minutes). `sky_tonight` is pure and
fed plain data; `get_sky_tonight` gathers it from the store.
"""

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import list_events
from homeserver.store.repo import Repository

SYNODIC_MONTH = 29.530588853
STEP = timedelta(minutes=10)
SEARCH_HORIZON = timedelta(hours=36)
DARK_SUN_ALTITUDE = -12.0  # nautical twilight is over: dark enough for aurora
MOON_HORIZON = -0.3
KP_SLOT = timedelta(hours=3)
MIN_STARS_WINDOW = timedelta(hours=1)
MAX_KP_AGE = timedelta(hours=6)  # how far back a slot still counts as "the current slot"

PHASES = (
    "new moon",
    "waxing crescent",
    "first quarter",
    "waxing gibbous",
    "full moon",
    "waning gibbous",
    "last quarter",
    "waning crescent",
)


@dataclass(frozen=True)
class KpIn:
    time: datetime  # slot start, timezone-aware
    kp: float


@dataclass(frozen=True)
class CloudHour:
    time: datetime  # hour start, timezone-aware
    pct: float


@dataclass(frozen=True)
class BusyBlock:
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Moon:
    phase: str
    illumination: float  # 0..1
    age_days: float


@dataclass(frozen=True)
class SkyTonight:
    kind: Literal["aurora", "stars"]
    window_start: datetime
    window_end: datetime
    max_kp: float | None
    cloud_pct: float
    moon_phase: str
    moon_illumination: float
    moon_set: datetime | None  # moon sets during the night, after the window starts
    free: bool  # no calendar event overlaps the window


def _days_since_j2000(moment: datetime) -> float:
    return (moment.astimezone(UTC) - datetime(2000, 1, 1, 12, tzinfo=UTC)).total_seconds() / 86400


def _sun_longitude(n: float) -> float:
    mean = 280.460 + 0.9856474 * n
    g = math.radians(357.528 + 0.9856003 * n)
    return (mean + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g)) % 360


def _altitude(ra: float, dec: float, n: float, lat: float, lon: float) -> float:
    """Altitude in degrees of a body with right ascension and declination (radians)."""
    gmst = 280.46061837 + 360.98564736629 * n
    hour_angle = math.radians((gmst + lon) % 360) - ra
    phi = math.radians(lat)
    return math.degrees(
        math.asin(
            math.sin(phi) * math.sin(dec) + math.cos(phi) * math.cos(dec) * math.cos(hour_angle)
        )
    )


def sun_altitude(moment: datetime, lat: float, lon: float) -> float:
    n = _days_since_j2000(moment)
    lam = math.radians(_sun_longitude(n))
    eps = math.radians(23.439 - 0.0000004 * n)
    ra = math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))
    dec = math.asin(math.sin(eps) * math.sin(lam))
    return _altitude(ra, dec, n, lat, lon)


def moon_altitude(moment: datetime, lat: float, lon: float) -> float:
    n = _days_since_j2000(moment)
    mean = 218.316 + 13.176396 * n
    anomaly = math.radians(134.963 + 13.064993 * n)
    argument = math.radians(93.272 + 13.229350 * n)
    lam = math.radians(mean + 6.289 * math.sin(anomaly))
    beta = math.radians(5.128 * math.sin(argument))
    eps = math.radians(23.439 - 0.0000004 * n)
    ra = math.atan2(math.sin(lam) * math.cos(eps) - math.tan(beta) * math.sin(eps), math.cos(lam))
    dec = math.asin(math.sin(beta) * math.cos(eps) + math.cos(beta) * math.sin(eps) * math.sin(lam))
    return _altitude(ra, dec, n, lat, lon)


def moon_phase(moment: datetime) -> Moon:
    """Phase from the Moon's elongation from the Sun (ecliptic longitudes)."""
    n = _days_since_j2000(moment)
    anomaly = math.radians(134.963 + 13.064993 * n)
    moon_lon = 218.316 + 13.176396 * n + 6.289 * math.sin(anomaly)
    elongation = (moon_lon - _sun_longitude(n)) % 360
    illumination = (1 - math.cos(math.radians(elongation))) / 2
    return Moon(
        phase=PHASES[int(((elongation + 22.5) % 360) // 45)],
        illumination=round(illumination, 3),
        age_days=round(elongation / 360 * SYNODIC_MONTH, 1),
    )


def is_dark(moment: datetime, lat: float, lon: float) -> bool:
    return sun_altitude(moment, lat, lon) < DARK_SUN_ALTITUDE


def moon_set_after(start: datetime, lat: float, lon: float, until: datetime) -> datetime | None:
    """First moment in [start, until] where the Moon goes below the horizon."""
    t = start
    up = moon_altitude(t, lat, lon) > MOON_HORIZON
    while t < until:
        t += STEP
        now_up = moon_altitude(t, lat, lon) > MOON_HORIZON
        if up and not now_up:
            return t
        up = now_up
    return None


def dark_window(now: datetime, lat: float, lon: float) -> tuple[datetime, datetime] | None:
    """The coming (or current) dark stretch: from dusk (or now) to the following dawn."""
    t = now
    end_limit = now + SEARCH_HORIZON
    if not is_dark(t, lat, lon):
        while t < end_limit and not is_dark(t, lat, lon):
            t += STEP
        if t >= end_limit:
            return None  # no real night (high summer)
    start = max(t, now)
    while t < end_limit and is_dark(t, lat, lon):
        t += STEP
    return start, t


def _kp_at(slots: list[KpIn], moment: datetime) -> float | None:
    best: KpIn | None = None
    for s in slots:
        if s.time <= moment < s.time + KP_SLOT and (best is None or s.time > best.time):
            best = s
    return None if best is None else best.kp


def _cloud_at(hours: list[CloudHour], moment: datetime) -> float | None:
    for h in hours:
        if h.time <= moment < h.time + timedelta(hours=1):
            return h.pct
    return None


def sky_tonight(
    kp_slots: list[KpIn],
    cloud_hours: list[CloudHour],
    moon: Moon,
    calendar_events: list[BusyBlock],
    now: datetime,
    *,
    lat: float,
    lon: float,
    kp_threshold: float = 5.0,
    cloud_max_pct: float = 40.0,
    show_stars: bool = False,
) -> SkyTonight | None:
    """Aurora chance in tonight's dark, clear stretch; None unless there is something to show.

    The aurora window runs from the first to the last 10-minute step where it is dark, the sky is
    clear (cloud below `cloud_max_pct`) and Kp is at least `kp_threshold`. On clear dark nights
    without aurora, `show_stars` gives a "stars" result instead. Busy calendar still returns the
    result, with `free` false.
    """
    night = dark_window(now, lat, lon)
    if night is None:
        return None
    start, end = night
    clear: list[tuple[datetime, float, float | None]] = []  # (time, cloud, kp)
    t = start
    while t < end:
        cloud = _cloud_at(cloud_hours, t)
        if cloud is not None and cloud < cloud_max_pct:
            clear.append((t, cloud, _kp_at(kp_slots, t)))
        t += STEP
    aurora = [c for c in clear if c[2] is not None and c[2] >= kp_threshold]
    if aurora:
        kind: Literal["aurora", "stars"] = "aurora"
        steps = aurora
    elif show_stars and len(clear) * STEP >= MIN_STARS_WINDOW:
        kind = "stars"
        steps = clear
    else:
        return None
    w_start, w_end = steps[0][0], steps[-1][0] + STEP
    kps = [c[2] for c in aurora if c[2] is not None]
    return SkyTonight(
        kind=kind,
        window_start=w_start,
        window_end=w_end,
        max_kp=max(kps) if kind == "aurora" else None,
        cloud_pct=round(sum(c[1] for c in steps) / len(steps)),
        moon_phase=moon.phase,
        moon_illumination=moon.illumination,
        moon_set=moon_set_after(w_start, lat, lon, end),
        free=not any(b.start < w_end and b.end > w_start for b in calendar_events),
    )


def _parse_instant(text: str, tz: ZoneInfo) -> datetime:
    parsed = datetime.fromisoformat(text)
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=tz)


def get_sky_tonight(repo: Repository, settings: Settings, clock: Clock) -> SkyTonight | None:
    now = clock.now()
    tz = ZoneInfo(settings.timezone)
    kp_slots = [
        KpIn(time=r.observed_at, kp=float(r.payload["kp"]))
        for r in repo.list_records("space_weather", "kp", since=now - MAX_KP_AGE)
    ]
    weather = repo.latest_record("weather", "current")
    cloud_hours: list[CloudHour] = []
    if weather is not None:
        for row in weather.payload.get("cloud_hours", []):
            cloud_hours.append(
                CloudHour(time=datetime.fromisoformat(row["time"]), pct=float(row["pct"]))
            )
    busy: list[BusyBlock] = []
    snapshot = list_events(repo, settings, clock)
    if snapshot is not None:
        for e in snapshot.events:
            if e.all_day:
                continue
            busy.append(BusyBlock(_parse_instant(e.start, tz), _parse_instant(e.end, tz)))
    return sky_tonight(
        kp_slots,
        cloud_hours,
        moon_phase(now),
        busy,
        now,
        lat=settings.home_lat,
        lon=settings.home_lon,
        kp_threshold=settings.sky_kp_threshold,
        cloud_max_pct=settings.sky_cloud_max_pct,
        show_stars=settings.sky_show_stars,
    )


def sky_line(sky: SkyTonight, tz: ZoneInfo) -> str:
    """One calm line, e.g. "Aurora chance tonight 21:00-24:00, clear skies, moon sets 20:40, you
    are free". Mirrors web/src/components/SkyNote.tsx."""

    def hhmm(moment: datetime) -> str:
        return moment.astimezone(tz).strftime("%H:%M")

    head = "Aurora chance tonight" if sky.kind == "aurora" else "Clear stars tonight"
    parts = [f"{head} {hhmm(sky.window_start)}-{hhmm(sky.window_end)}", "clear skies"]
    if sky.moon_set is not None:
        parts.append(f"moon sets {hhmm(sky.moon_set)}")
    parts.append("you are free" if sky.free else "calendar busy")
    return ", ".join(parts)
