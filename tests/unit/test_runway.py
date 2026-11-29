import shutil
import socket
import ssl
import subprocess
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from homeserver.core.config import Settings
from homeserver.runway import fetch_cert_not_after, runway
from homeserver.sources.base import Record
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
GB = 1_000_000_000


class Repo:
    def __init__(self, records: list[Record]) -> None:
        self._records = records

    def latest_record(self, source: str, kind: str) -> Record | None:
        return self._records[-1] if self._records else None

    def list_records(self, source: str, kind: str, since: datetime | None = None) -> list[Record]:
        return [r for r in self._records if since is None or r.observed_at >= since]


def settings(**over: Any) -> Settings:
    return Settings(database_url="postgresql://x/test", home_lat=55.68, home_lon=12.57, **over)


def rec(at: datetime, used_gb: float, backup_min: float | None = 60.0) -> Record:
    payload: dict[str, Any] = {
        "disks": [
            {
                "path": "/",
                "total_bytes": 100 * GB,
                "used_bytes": int(used_gb * GB),
                "free_bytes": int((100 - used_gb) * GB),
            }
        ],
        "backup_age_minutes": backup_min,
    }
    return Record("server", "metrics", at.isoformat(), payload, at)


def run(
    records: list[Record], settings_: Settings | None = None, cert: Any = None
) -> dict[str, Any]:
    items = runway(Repo(records), settings_ or settings(), FixedClock(NOW), cert)
    return {i.name: i for i in items}


def test_certificate_days_left_from_fetcher() -> None:
    seen: list[tuple[str, int]] = []

    def fetch(host: str, port: int) -> datetime:
        seen.append((host, port))
        return NOW + timedelta(days=20, hours=12)

    items = run([], settings(public_host="hub.example.com"), fetch)

    assert items["certificate"].days_left == 20.5
    assert seen == [("hub.example.com", 443)]


def test_certificate_uses_cert_address_override() -> None:
    seen: list[tuple[str, int]] = []

    def fetch(host: str, port: int) -> datetime:
        seen.append((host, port))
        return NOW + timedelta(days=5)

    run([], settings(public_host="hub.example.com", runway_cert_address="caddy:8443"), fetch)

    assert seen == [("caddy", 8443)]


def test_certificate_unknown_without_name() -> None:
    item = run([])["certificate"]

    assert item.days_left is None
    assert item.reason == "no HTTPS name configured"


def test_certificate_unknown_when_handshake_fails() -> None:
    def fetch(host: str, port: int) -> datetime:
        raise ConnectionRefusedError("refused")

    item = run([], settings(public_host="hub.example.com"), fetch)["certificate"]

    assert item.days_left is None
    assert item.reason is not None and "refused" in item.reason


def test_expired_certificate_is_zero_days() -> None:
    item = run([], settings(public_host="h"), lambda h, p: NOW - timedelta(days=2))["certificate"]

    assert item.days_left == 0.0


def test_disk_linear_fit_days_until_90_percent() -> None:
    # +1 GB per day, 50 GB used now: 40 GB to the 90 GB mark.
    records = [rec(NOW - timedelta(days=d), 50 - d) for d in range(10, -1, -1)]

    assert run(records)["disk:/"].days_left == 40.0


def test_disk_unknown_when_not_growing() -> None:
    records = [rec(NOW - timedelta(days=d), 50) for d in range(5, -1, -1)]
    item = run(records)["disk:/"]

    assert item.days_left is None
    assert item.reason == "usage is not growing"


def test_disk_unknown_with_too_little_history() -> None:
    item = run([rec(NOW - timedelta(hours=1), 50), rec(NOW, 51)])["disk:/"]

    assert item.days_left is None
    assert item.reason == "less than a day of history"


def test_disk_unknown_without_metrics() -> None:
    assert run([])["disk"].reason == "no host metrics yet"


def test_disk_already_over_90_percent_is_zero() -> None:
    records = [rec(NOW - timedelta(days=2), 91), rec(NOW, 92)]

    assert run(records)["disk:/"].days_left == 0.0


def test_backup_days_until_critical_age() -> None:
    # Critical at 72 h (3 days); the newest backup is 1 day old.
    item = run([rec(NOW, 50, backup_min=1440.0)])["backup"]

    assert item.days_left == 2.0


def test_backup_past_critical_age_is_zero() -> None:
    assert run([rec(NOW, 50, backup_min=10_000.0)])["backup"].days_left == 0.0


def test_backup_unknown_when_none_found() -> None:
    item = run([rec(NOW, 50, backup_min=None)])["backup"]

    assert item.days_left is None
    assert item.reason == "no backup found"


def test_sorted_ascending_with_unknown_last() -> None:
    records = [rec(NOW - timedelta(days=d), 50 - d, backup_min=1440.0) for d in range(10, -1, -1)]
    items = runway(
        Repo(records),
        settings(public_host="h"),
        FixedClock(NOW),
        lambda h, p: NOW + timedelta(days=30),
    )

    assert [i.name for i in items] == ["backup", "certificate", "disk:/"]
    assert [i.days_left for i in items] == [2.0, 30.0, 40.0]
    unknown = runway(Repo([]), settings(), FixedClock(NOW))
    assert all(i.days_left is None for i in unknown)


@pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl not installed")
def test_fetch_cert_not_after_from_local_tls_server(tmp_path: Path) -> None:
    key, crt = tmp_path / "key.pem", tmp_path / "crt.pem"
    subprocess.run(  # noqa: S603
        [
            str(shutil.which("openssl")), "req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(key),
            "-out", str(crt), "-days", "10", "-subj", "/CN=localhost",
            "-addext", "subjectAltName=DNS:localhost",
        ],
        check=True,
        capture_output=True,
    )  # fmt: skip
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.load_cert_chain(crt, key)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    def serve() -> None:
        conn, _ = listener.accept()
        try:
            with server_ctx.wrap_socket(conn, server_side=True):
                pass
        except OSError:
            pass

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        not_after = fetch_cert_not_after(
            "127.0.0.1", port, server_name="localhost", cafile=str(crt)
        )
    finally:
        thread.join(5)
        listener.close()

    delta = not_after - datetime.now(UTC)
    assert timedelta(days=9) < delta <= timedelta(days=10, minutes=1)
