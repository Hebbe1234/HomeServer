"""Sun patch: when does the sun actually reach each window today?

Pure module, no I/O and no settings import (config imports the parser from here). A window is
a compass range plus the lowest sun height that clears the neighbouring buildings. The sun is
"in the patch" when it is inside the range, above that height and the direct normal irradiance
for the hour exceeds 120 W/m2 (the WMO sunshine threshold Open-Meteo uses).
"""

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

IRRADIANCE_THRESHOLD = 120.0  # W/m2, strictly above counts as sunshine
MIN_PATCH = timedelta(minutes=20)
STEP_MINUTES = 1

_WINDOW = re.compile(r"^([^:@,\s][^:@,]*):(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)@(\d+(?:\.\d+)?)$")


@dataclass(frozen=True)
class SunWindow:
    name: str
    az_from: float  # compass degrees, 0 = north, clockwise
    az_to: float  # may be smaller than az_from: the range wraps through north
    min_height: float  # lowest sun elevation in degrees that clears the neighbours


def parse_sun_windows(spec: str) -> list[SunWindow]:
    """Parse `name:from-to@height,...`; blank is no windows, malformed raises ValueError."""
    if not spec.strip():
        return []
    windows: list[SunWindow] = []
    for part in spec.split(","):
        match = _WINDOW.match(part.strip())
        if match is None:
            raise ValueError(
                "sun windows must look like name:from-to@height, e.g. kitchen:200-250@6"
            )
        name = match.group(1).strip()
        az_from, az_to, height = (float(match.group(i)) for i in (2, 3, 4))
        if not (0 <= az_from <= 360 and 0 <= az_to <= 360) or az_from == az_to:
            raise ValueError("sun window azimuths must be 0-360 and differ")
        if not 0 <= height <= 90:
            raise ValueError("sun window clearing height must be 0-90 degrees")
        if any(w.name == name for w in windows):
            raise ValueError("sun window names must be unique")
        windows.append(SunWindow(name, az_from, az_to, height))
    return windows


def in_azimuth_range(azimuth: float, az_from: float, az_to: float) -> bool:
    azimuth %= 360
    az_from %= 360
    az_to %= 360
    if az_from <= az_to:
        return az_from <= azimuth <= az_to
    return azimuth >= az_from or azimuth <= az_to


def _position(moment: datetime, lat: float, lon: float) -> tuple[float, float]:
    n = (moment.astimezone(UTC) - datetime(2000, 1, 1, 12, tzinfo=UTC)).total_seconds() / 86400
    mean = 280.460 + 0.9856474 * n
    g = math.radians(357.528 + 0.9856003 * n)
    lam = math.radians((mean + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g)) % 360)
    eps = math.radians(23.439 - 0.0000004 * n)
    ra = math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))
    dec = math.asin(math.sin(eps) * math.sin(lam))
    gmst = 280.46061837 + 360.98564736629 * n
    hour_angle = math.radians((gmst + lon) % 360) - ra  # positive = west of the meridian
    phi = math.radians(lat)
    elevation = math.asin(
        math.sin(phi) * math.sin(dec) + math.cos(phi) * math.cos(dec) * math.cos(hour_angle)
    )
    azimuth = math.atan2(
        math.sin(hour_angle),
        math.cos(hour_angle) * math.sin(phi) - math.tan(dec) * math.cos(phi),
    )
    return (math.degrees(azimuth) + 180) % 360, math.degrees(elevation)


def solar_position(day: date, hour: float, lat: float, lon: float, tz: str) -> tuple[float, float]:
    """(azimuth, elevation) in degrees at local wall-clock `hour` (e.g. 12.5) of `day`."""
    midnight = datetime(day.year, day.month, day.day, tzinfo=ZoneInfo(tz))
    return _position(midnight + timedelta(hours=hour), lat, lon)


def sun_patches(
    day: date,
    windows: Sequence[SunWindow],
    hourly_irradiance: Mapping[int, float],
    lat: float,
    lon: float,
    tz: str,
) -> dict[str, list[tuple[datetime, datetime]]]:
    """Per window name, the local time ranges where the sun reaches it.

    `hourly_irradiance` maps the local hour (0-23) of `day` to direct normal irradiance in W/m2;
    a missing hour counts as no sun. Adjacent minutes merge and ranges under 20 minutes drop.
    """
    zone = ZoneInfo(tz)
    midnight = datetime(day.year, day.month, day.day, tzinfo=zone)
    steps = [midnight + timedelta(minutes=m) for m in range(0, 24 * 60, STEP_MINUTES)]
    sky = [(t, *_position(t, lat, lon)) for t in steps]
    result: dict[str, list[tuple[datetime, datetime]]] = {}
    for win in windows:
        ranges: list[tuple[datetime, datetime]] = []
        start: datetime | None = None
        for moment, azimuth, elevation in sky:
            lit = (
                elevation > 0
                and elevation >= win.min_height
                and in_azimuth_range(azimuth, win.az_from, win.az_to)
                and hourly_irradiance.get(moment.hour, 0.0) > IRRADIANCE_THRESHOLD
            )
            if lit and start is None:
                start = moment
            elif not lit and start is not None:
                ranges.append((start, moment))
                start = None
        if start is not None:
            ranges.append((start, midnight + timedelta(days=1)))
        result[win.name] = [(s, e) for s, e in ranges if e - s >= MIN_PATCH]
    return result
