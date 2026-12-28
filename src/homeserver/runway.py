"""Runway: how many days until something on the box runs out or expires.

Each expirable yields a `RunwayItem` with the days left, or `None` plus a reason when the hub
cannot tell. Items are sorted by urgency (fewest days first, unknown last).
"""

import os
import socket
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.data_diet import get_data_diet
from homeserver.sources.base import Record
from homeserver.store.repo import Repository

DISK_FULL_PERCENT = 90.0
DISK_WINDOW_DAYS = 30
DISK_MIN_SPAN = timedelta(hours=24)

CERT_HINT = "Check the Caddy container and its DNS challenge token (README: HTTPS on the LAN)"
DISK_HINT = "Free space (docker system prune, old backups) or grow the disk"
BACKUP_HINT = "Run deploy/backup.sh and check its cron job"

RESTORE_HINT = (
    "Data diet: see GET /data-diet; trim the heaviest tables or move the dumps to faster disk"
)
GOOGLE_HINT = "Re-consent: open /oauth/google/start (wiki: Google Calendar)"
GARMIN_HINT = "Log in again: python -m homeserver.sources.garmin.login (wiki: Garmin)"
STORYGRAPH_HINT = (
    "Copy a fresh remember_user_token cookie into STORYGRAPH_COOKIE and set "
    "STORYGRAPH_COOKIE_SET_ON (wiki: StoryGraph)"
)
ELOVERBLIK_HINT = (
    "Create a new refresh token on eloverblik.dk, set ELOVERBLIK_REFRESH_TOKEN and "
    "ELOVERBLIK_TOKEN_EXPIRES (wiki: Meter)"
)
GOOGLE_TESTING_DAYS = 7
SUBSCRIPTION_DAYS = 14  # list charges due within two weeks
SUBSCRIPTION_FRESH = timedelta(days=2)  # ignore subscription records from older runs
SUBSCRIPTION_HINT = "Next charge from your budget; cancel before it if you no longer use it"

# Warn ahead of expiry: tokens, cookies and the certificate under 14 days, disk under 30. The
# backup item counts days until the health verdict turns critical, so only the last day matters.
URGENT_DAYS = 14.0
URGENT_DISK_DAYS = 30.0
URGENT_BACKUP_DAYS = 1.0
BANNER_ITEMS = 3

CertFetcher = Callable[[str, int], datetime]


@dataclass(frozen=True)
class RunwayItem:
    name: str
    days_left: float | None  # None: unknown, see `reason`
    renew_hint: str
    reason: str | None = None


def is_urgent(item: RunwayItem) -> bool:
    if item.days_left is None:
        return False
    if item.name.endswith(" charges"):
        return False  # informational, never a banner item
    if item.name.startswith("disk"):
        limit = URGENT_DISK_DAYS
    elif item.name == "restore":
        return item.days_left == 0.0  # amber only once a restore is estimated over the threshold
    elif item.name == "backup":
        limit = URGENT_BACKUP_DAYS
    else:
        limit = URGENT_DAYS
    return item.days_left < limit


def urgent_items(items: list[RunwayItem], limit: int = BANNER_ITEMS) -> list[RunwayItem]:
    """The most urgent items under their thresholds (the input is already sorted by urgency)."""
    return [i for i in items if is_urgent(i)][:limit]


def fetch_cert_not_after(
    host: str, port: int = 443, *, server_name: str | None = None, cafile: str | None = None
) -> datetime:
    """notAfter of the certificate served at host:port (verified TLS handshake)."""
    context = ssl.create_default_context(cafile=cafile)
    with (
        socket.create_connection((host, port), timeout=5) as sock,
        context.wrap_socket(sock, server_hostname=server_name or host) as tls,
    ):
        cert = tls.getpeercert()
    if not cert or "notAfter" not in cert:
        raise ssl.SSLError("no certificate presented")
    return datetime.fromtimestamp(ssl.cert_time_to_seconds(str(cert["notAfter"])), UTC)


def _days(delta: timedelta) -> float:
    return round(delta.total_seconds() / 86400, 1)


def certificate_item(settings: Settings, now: datetime, fetch: CertFetcher | None) -> RunwayItem:
    name = "certificate"
    if not settings.public_host:
        return RunwayItem(name, None, CERT_HINT, "no HTTPS name configured")
    host, port = settings.public_host, 443
    if settings.runway_cert_address:
        host, _, p = settings.runway_cert_address.partition(":")
        port = int(p) if p.isdigit() else 443
    try:
        if fetch is not None:
            not_after = fetch(host, port)
        else:
            not_after = fetch_cert_not_after(host, port, server_name=settings.public_host)
    except (OSError, ssl.SSLError, ValueError) as exc:
        return RunwayItem(name, None, CERT_HINT, f"TLS handshake failed: {exc}")
    return RunwayItem(name, max(0.0, _days(not_after - now)), CERT_HINT)


def _fit_days_to_full(
    points: list[tuple[float, float]], total: float, now_s: float
) -> float | None:
    """Days until the least-squares line through (seconds, used bytes) reaches the full mark."""
    n = len(points)
    mean_x = sum(x for x, _ in points) / n
    mean_y = sum(y for _, y in points) / n
    var = sum((x - mean_x) ** 2 for x, _ in points)
    if var == 0:
        return None
    slope = sum((x - mean_x) * (y - mean_y) for x, y in points) / var  # bytes per second
    if slope <= 0:
        return None
    current = mean_y + slope * (now_s - mean_x)
    remaining = total * DISK_FULL_PERCENT / 100 - current
    return max(0.0, remaining / slope / 86400)


def disk_items(
    repo: Repository, now: datetime, *, only_when_full: bool = False
) -> list[RunwayItem]:
    """Disk runway per mount; with only_when_full, nothing until a disk is at the full mark."""
    records = repo.list_records("server", "metrics", since=now - timedelta(days=DISK_WINDOW_DAYS))
    if not records:
        if only_when_full:
            return []
        return [RunwayItem("disk", None, DISK_HINT, "no host metrics yet")]
    paths: dict[str, list[tuple[float, float, float]]] = {}
    for rec in records:
        for disk in rec.payload.get("disks") or []:
            used, total = disk.get("used_bytes"), disk.get("total_bytes")
            if isinstance(used, int | float) and isinstance(total, int | float) and total > 0:
                paths.setdefault(str(disk.get("path")), []).append(
                    (rec.observed_at.timestamp(), float(used), float(total))
                )
    if not paths:
        if only_when_full:
            return []
        return [RunwayItem("disk", None, DISK_HINT, "no disk readings in the metrics")]
    items: list[RunwayItem] = []
    for path, samples in sorted(paths.items()):
        name = f"disk:{path}"
        span = samples[-1][0] - samples[0][0]
        total = samples[-1][2]
        if samples[-1][1] >= total * DISK_FULL_PERCENT / 100:
            items.append(RunwayItem(name, 0.0, DISK_HINT))
        elif only_when_full:
            continue
        elif len(samples) < 2 or span < DISK_MIN_SPAN.total_seconds():
            items.append(RunwayItem(name, None, DISK_HINT, "less than a day of history"))
        else:
            days = _fit_days_to_full([(t, u) for t, u, _ in samples], total, now.timestamp())
            if days is None:
                items.append(RunwayItem(name, None, DISK_HINT, "usage is not growing"))
            else:
                items.append(RunwayItem(name, round(days, 1), DISK_HINT))
    return items


def backup_item(repo: Repository, settings: Settings) -> RunwayItem:
    """Days until the newest backup is old enough to count as critical for the health verdict."""
    name = "backup"
    latest = repo.latest_record("server", "metrics")
    if latest is None:
        return RunwayItem(name, None, BACKUP_HINT, "no host metrics yet")
    age = latest.payload.get("backup_age_minutes")
    if not isinstance(age, int | float):
        return RunwayItem(name, None, BACKUP_HINT, "no backup found")
    limit_days = settings.health_backup_critical_hours / 24
    return RunwayItem(name, max(0.0, round(limit_days - age / 1440, 1)), BACKUP_HINT)


def restore_item(repo: Repository, now: datetime) -> RunwayItem:
    """Days until the estimated restore time passes the alert threshold (0 when already over)."""
    name = "restore"
    diet = get_data_diet(repo, now)
    if not diet.enough_data:
        return RunwayItem(name, None, RESTORE_HINT, diet.message)
    if diet.restore_minutes_now is None:
        return RunwayItem(name, None, RESTORE_HINT, "no backup size and duration logged yet")
    hint = f"{RESTORE_HINT} (restore about {diet.restore_minutes_now:.0f} min now)"
    if diet.days_to_restore_alert is None:
        return RunwayItem(
            name, None, hint, f"restore about {diet.restore_minutes_now:.0f} min, not growing"
        )
    return RunwayItem(name, diet.days_to_restore_alert, hint)


def google_item(repo: Repository, settings: Settings, now: datetime) -> RunwayItem | None:
    """Google refresh token: 7 days from the last consent while the OAuth app is in Testing."""
    name = "google"
    token = repo.get_oauth_token("google")
    if token is None:
        return None
    if not settings.google_oauth_testing:
        return RunwayItem(name, None, GOOGLE_HINT, "published app: no fixed expiry")
    left = timedelta(days=GOOGLE_TESTING_DAYS) - (now - token.updated_at)
    return RunwayItem(
        name,
        max(0.0, _days(left)),
        GOOGLE_HINT + "; Testing-mode tokens last 7 days, publish the app to stop this",
    )


def garmin_item(settings: Settings, now: datetime) -> RunwayItem | None:
    """Garmin session: age of the token file against the configured lifetime."""
    try:
        mtime = os.stat(Path(settings.garmin_token_file)).st_mtime
    except OSError:
        return None
    age = now - datetime.fromtimestamp(mtime, UTC)
    left = timedelta(days=settings.garmin_session_lifetime_days) - age
    return RunwayItem("garmin", max(0.0, _days(left)), GARMIN_HINT)


def storygraph_item(settings: Settings, now: datetime) -> RunwayItem | None:
    """StoryGraph cookie: days since it was set against the configured lifetime."""
    if settings.storygraph_cookie is None or not settings.storygraph_username:
        return None
    set_on = settings.storygraph_cookie_set_on
    if set_on is None:
        return RunwayItem(
            "storygraph", None, STORYGRAPH_HINT, "STORYGRAPH_COOKIE_SET_ON is not set"
        )
    age = now - datetime.combine(set_on, time(), UTC)
    left = timedelta(days=settings.storygraph_cookie_lifetime_days) - age
    return RunwayItem("storygraph", max(0.0, _days(left)), STORYGRAPH_HINT)


def eloverblik_item(settings: Settings, now: datetime) -> RunwayItem | None:
    """Eloverblik refresh token: days until the expiry date given in the settings."""
    if settings.eloverblik_refresh_token is None:
        return None
    expires = settings.eloverblik_token_expires
    if expires is None:
        return RunwayItem(
            "eloverblik", None, ELOVERBLIK_HINT, "ELOVERBLIK_TOKEN_EXPIRES is not set"
        )
    left = datetime.combine(expires, time(), UTC) - now
    return RunwayItem("eloverblik", max(0.0, _days(left)), ELOVERBLIK_HINT)


def subscription_items(repo: Repository, now: datetime) -> list[RunwayItem]:
    """ "<payee> charges" with the days until the next charge, for charges within 14 days."""
    newest: dict[str, Record] = {}
    for rec in repo.list_records("ynab", "subscription", since=now - SUBSCRIPTION_FRESH):
        newest[rec.external_id] = rec  # oldest first: the last one wins
    items: list[RunwayItem] = []
    for rec in newest.values():
        try:
            due = date.fromisoformat(str(rec.payload["next_charge"]))
        except (KeyError, ValueError):
            continue
        days = (due - now.date()).days
        if days <= SUBSCRIPTION_DAYS:
            items.append(
                RunwayItem(
                    f"{rec.payload.get('payee', rec.external_id)} charges",
                    max(0, days),
                    SUBSCRIPTION_HINT,
                )
            )
    return items


def runway(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    cert_fetcher: CertFetcher | None = None,
) -> list[RunwayItem]:
    """All tracked expirables, most urgent first; items with unknown days come last."""
    now = clock.now()
    items = [
        certificate_item(settings, now, cert_fetcher),
        *disk_items(repo, now, only_when_full=True),
        backup_item(repo, settings),
        restore_item(repo, now),
        *subscription_items(repo, now),
    ]
    items += [
        i
        for i in (
            google_item(repo, settings, now),
            garmin_item(settings, now),
            storygraph_item(settings, now),
            eloverblik_item(settings, now),
        )
        if i is not None
    ]
    return sorted(items, key=lambda i: (i.days_left is None, i.days_left or 0.0, i.name))
