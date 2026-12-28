import os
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
from homeserver.runway import disk_items, fetch_cert_not_after, is_urgent, runway
from homeserver.sources.base import Record
from homeserver.store.repo import OAuthToken
from tests.helpers import FixedClock

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
GB = 1_000_000_000


class Repo:
    def __init__(self, records: list[Record]) -> None:
        self._records = records
        self.tokens: dict[str, OAuthToken] = {}

    def get_oauth_token(self, provider: str) -> OAuthToken | None:
        return self.tokens.get(provider)

    def latest_record(self, source: str, kind: str) -> Record | None:
        return self._records[-1] if self._records else None

    def list_records(self, source: str, kind: str, since: datetime | None = None) -> list[Record]:
        return [
            r
            for r in self._records
            if r.source == source and r.kind == kind and (since is None or r.observed_at >= since)
        ]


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
    records: list[Record],
    settings_: Settings | None = None,
    cert: Any = None,
    repo: Repo | None = None,
) -> dict[str, Any]:
    items = runway(repo or Repo(records), settings_ or settings(), FixedClock(NOW), cert)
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


def disk(records: list[Record]) -> dict[str, Any]:
    return {i.name: i for i in disk_items(Repo(records), NOW)}


def test_disk_linear_fit_days_until_90_percent() -> None:
    # +1 GB per day, 50 GB used now: 40 GB to the 90 GB mark.
    records = [rec(NOW - timedelta(days=d), 50 - d) for d in range(10, -1, -1)]

    assert disk(records)["disk:/"].days_left == 40.0


def test_disk_unknown_when_not_growing() -> None:
    records = [rec(NOW - timedelta(days=d), 50) for d in range(5, -1, -1)]
    item = disk(records)["disk:/"]

    assert item.days_left is None
    assert item.reason == "usage is not growing"


def test_disk_unknown_with_too_little_history() -> None:
    item = disk([rec(NOW - timedelta(hours=1), 50), rec(NOW, 51)])["disk:/"]

    assert item.days_left is None
    assert item.reason == "less than a day of history"


def test_disk_unknown_without_metrics() -> None:
    assert disk([])["disk"].reason == "no host metrics yet"


def test_disk_already_over_90_percent_is_zero() -> None:
    records = [rec(NOW - timedelta(days=2), 91), rec(NOW, 92)]

    assert run(records)["disk:/"].days_left == 0.0


def test_runway_hides_disk_below_90_percent_even_when_filling_fast() -> None:
    # 50 GB used, +10 GB per day: 4 days to 90 GB, but the runway stays quiet until it is over.
    records = [rec(NOW - timedelta(days=d), 50 - 10 * d) for d in range(3, -1, -1)]
    names = run(records)

    assert not any(n.startswith("disk") for n in names)


def test_runway_hides_disk_when_there_are_no_metrics() -> None:
    assert not any(n.startswith("disk") for n in run([]))


def test_runway_shows_disk_once_usage_is_exactly_90_percent() -> None:
    records = [rec(NOW - timedelta(days=2), 80), rec(NOW, 90)]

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
    records = [rec(NOW - timedelta(days=d), 92 - d, backup_min=1440.0) for d in range(10, -1, -1)]
    items = runway(
        Repo(records),
        settings(public_host="h"),
        FixedClock(NOW),
        lambda h, p: NOW + timedelta(days=30),
    )

    assert [i.name for i in items] == ["disk:/", "backup", "certificate", "restore"]
    assert [i.days_left for i in items] == [0.0, 2.0, 30.0, None]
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


def google_repo(updated_days_ago: float) -> Repo:
    repo = Repo([])
    repo.tokens["google"] = OAuthToken(
        "google", "secret", "calendar", NOW - timedelta(days=updated_days_ago)
    )
    return repo


def test_google_not_listed_without_token() -> None:
    assert "google" not in run([], settings(google_oauth_testing=True))


def test_google_testing_mode_counts_down_seven_days() -> None:
    item = run([], settings(google_oauth_testing=True), repo=google_repo(2.5))["google"]

    assert item.days_left == 4.5
    assert "7 days" in (item.reason or "") or "Testing" in item.renew_hint


def test_google_testing_mode_expired_is_zero_with_hint() -> None:
    item = run([], settings(google_oauth_testing=True), repo=google_repo(9))["google"]

    assert item.days_left == 0.0
    assert item.renew_hint


def test_google_published_app_has_no_known_expiry() -> None:
    item = run([], settings(), repo=google_repo(30))["google"]

    assert item.days_left is None
    assert item.reason is not None


def test_garmin_not_listed_without_token_file(tmp_path: Path) -> None:
    assert "garmin" not in run([], settings(garmin_token_file=str(tmp_path / "none")))


def _garmin_file(tmp_path: Path, age_days: float) -> Path:
    f = tmp_path / "token"
    f.write_text("t")
    ts = (NOW - timedelta(days=age_days)).timestamp()
    os.utime(f, (ts, ts))
    return f


def test_garmin_session_age_against_lifetime(tmp_path: Path) -> None:
    f = _garmin_file(tmp_path, 100)

    item = run([], settings(garmin_token_file=str(f), garmin_session_lifetime_days=120))["garmin"]

    assert item.days_left == 20.0


def test_garmin_expired_is_zero(tmp_path: Path) -> None:
    f = _garmin_file(tmp_path, 400)

    assert run([], settings(garmin_token_file=str(f)))["garmin"].days_left == 0.0


def sg(**over: Any) -> Settings:
    return settings(storygraph_cookie="c", storygraph_username="u", **over)


def test_storygraph_not_listed_without_cookie() -> None:
    assert "storygraph" not in run([])


def test_storygraph_cookie_age_against_lifetime() -> None:
    s = sg(storygraph_cookie_set_on="2026-11-09", storygraph_cookie_lifetime_days=30)

    assert run([], s)["storygraph"].days_left == 9.5


def test_storygraph_expired_is_zero() -> None:
    s = sg(storygraph_cookie_set_on="2026-01-01")

    assert run([], s)["storygraph"].days_left == 0.0


def test_storygraph_unknown_without_set_date() -> None:
    item = run([], sg())["storygraph"]

    assert item.days_left is None
    assert item.reason is not None


def test_credential_settings_defaults() -> None:
    s = settings()

    assert s.google_oauth_testing is False
    assert s.garmin_session_lifetime_days == 365
    assert s.storygraph_cookie_lifetime_days == 30
    assert s.storygraph_cookie_set_on is None
    assert settings(storygraph_cookie_set_on="").storygraph_cookie_set_on is None


def _diet(day: int, total: int) -> Record:
    at = NOW - timedelta(days=day)
    payload = {"table": "t", "total_bytes": total, "live_rows": 1, "day": at.date().isoformat()}
    return Record("data_diet", "db_size_sample", f"t|{day}", payload, at)


def _dump(day: int, size: int, seconds: int) -> Record:
    at = NOW - timedelta(days=day)
    payload = {"dump_bytes": size, "seconds": seconds}
    return Record("data_diet", "backup_size_sample", at.isoformat(), payload, at)


def test_restore_row_unknown_without_enough_samples() -> None:
    item = run([_diet(0, GB)])["restore"]

    assert item.days_left is None
    assert item.reason == "not enough data"
    assert not is_urgent(item)


def test_restore_row_counts_days_until_ten_minutes() -> None:
    # 2 min restore now (60 s dump x2), dump doubles over the 90 day horizon -> +2 min / 90 days
    records = [_diet(d, GB + (10 - d) * GB // 10) for d in (9, 6, 3, 0)] + [_dump(0, GB, 60)]
    item = run(records)["restore"]

    assert item.days_left is not None and item.days_left > 30
    assert not is_urgent(item)


def test_restore_row_is_amber_above_ten_minutes() -> None:
    records = [_diet(d, GB + (10 - d) * GB // 10) for d in (9, 6, 3, 0)] + [_dump(0, GB, 600)]
    item = run(records)["restore"]

    assert item.days_left == 0.0
    assert is_urgent(item)


def el(**over: Any) -> Settings:
    return settings(eloverblik_refresh_token="t", eloverblik_metering_point="571", **over)  # noqa: S106


def test_eloverblik_not_listed_without_token() -> None:
    assert "eloverblik" not in run([])
    assert "eloverblik" not in run([], settings(eloverblik_token_expires="2027-01-01"))  # noqa: S106


def test_eloverblik_days_until_expiry() -> None:
    item = run([], el(eloverblik_token_expires="2026-12-09"))["eloverblik"]  # noqa: S106

    assert item.days_left == 9.5  # from 2026-11-29 12:00 to the start of 2026-12-09


def test_eloverblik_expired_is_zero() -> None:
    assert run([], el(eloverblik_token_expires="2026-01-01"))["eloverblik"].days_left == 0.0  # noqa: S106


def test_eloverblik_unknown_without_expiry_date() -> None:
    item = run([], el())["eloverblik"]

    assert item.days_left is None
    assert item.reason is not None


def sub_rec(payee: str, next_charge: str, observed: datetime = NOW) -> Record:
    payload: dict[str, Any] = {"payee": payee, "next_charge": next_charge, "amount": 129.0}
    return Record("ynab", "subscription", payee.lower(), payload, observed)


def test_subscription_charges_within_14_days_are_listed() -> None:
    items = run([sub_rec("Netflix", "2026-12-02"), sub_rec("Gym", "2026-12-20")])
    assert items["Netflix charges"].days_left == 3
    assert "Gym charges" not in items


def test_subscription_charge_today_is_zero_days() -> None:
    items = run([sub_rec("Netflix", "2026-11-29")])
    assert items["Netflix charges"].days_left == 0.0


def test_stale_subscription_records_are_ignored() -> None:
    old = NOW - timedelta(days=3)
    items = run([sub_rec("Netflix", "2026-12-02", old)])
    assert "Netflix charges" not in items


def test_only_the_newest_subscription_record_counts() -> None:
    older = NOW - timedelta(hours=6)
    items = run([sub_rec("Netflix", "2026-12-20", older), sub_rec("Netflix", "2026-12-01")])
    assert items["Netflix charges"].days_left == 2


def test_subscription_charges_are_not_urgent_banner_items() -> None:
    items = run([sub_rec("Netflix", "2026-12-02")])
    assert not is_urgent(items["Netflix charges"])
