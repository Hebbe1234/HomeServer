# ruff: noqa: S106, S107
from pathlib import Path
from typing import Any, ClassVar

import pytest

from homeserver.sources.garmin import client as gc
from homeserver.sources.garmin.auth import read_token, write_token


class AuthExpired(Exception):
    pass


class RateLimited(Exception):
    pass


class FakeGarmin:
    instances: ClassVar[list["FakeGarmin"]] = []

    def __init__(self, email: str | None = None, password: str | None = None) -> None:
        self.email = email
        self.calls: list[str] = []
        self.login_arg: str | None = None
        self.expired = False
        self.rate_limited = False
        self.client = self
        FakeGarmin.instances.append(self)

    def login(self, tokenstore: str | None = None) -> None:
        self.login_arg = tokenstore
        self.calls.append("login")
        if tokenstore == "stale":
            self.expired = True

    def dumps(self) -> str:
        return "fresh-token"

    def _guard(self, name: str) -> None:
        self.calls.append(name)
        if self.expired:
            raise AuthExpired
        if self.rate_limited:
            raise RateLimited

    def get_activities_by_date(self, start: str, end: str) -> list[dict[str, Any]]:
        self._guard("activities")
        return [
            {
                "activityId": 7,
                "activityName": "Morning run",
                "activityType": {"typeKey": "running"},
                "startTimeLocal": "2026-11-24 07:00:00",
                "distance": 5000.4,
                "duration": 1500.6,
                "calories": 400,
                "averageHR": 150.2,
            },
            {"activityId": "bad-shape"},
        ]

    def get_user_summary(self, day: str) -> dict[str, Any]:
        self._guard("summary")
        return {"totalSteps": 8123, "restingHeartRate": 52}

    def get_sleep_data(self, day: str) -> dict[str, Any]:
        self._guard("sleep")
        return {"dailySleepDTO": {"sleepTimeSeconds": 27000}}


@pytest.fixture(autouse=True)
def _fake(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeGarmin.instances = []
    monkeypatch.setattr(gc, "_AUTH_ERRORS", (AuthExpired,))
    monkeypatch.setattr(gc, "_RATE_ERRORS", (RateLimited,))


def _client(tmp_path: Path, token: str | None = "tok", creds: bool = False) -> gc.GarminClient:
    path = tmp_path / "token"
    if token:
        write_token(path, token)
    return gc.GarminClient(
        token_file=path,
        email="a@b.c" if creds else None,
        password="pw" if creds else None,
        factory=FakeGarmin,
    )


def test_activities_parsed_and_malformed_skipped(tmp_path: Path) -> None:
    acts = _client(tmp_path).fetch_activities("2026-11-20", "2026-11-24")
    assert acts == [
        gc.Activity(
            id=7,
            name="Morning run",
            type="running",
            start_local="2026-11-24 07:00:00",
            distance_m=5000,
            duration_s=1501,
            calories=400,
            avg_hr=150,
        )
    ]
    assert FakeGarmin.instances[0].login_arg == "tok"


def test_daily_summary_uses_two_calls(tmp_path: Path) -> None:
    c = _client(tmp_path)
    d = c.fetch_daily("2026-11-24")
    assert d == gc.DailySummary(day="2026-11-24", sleep_seconds=27000, resting_hr=52, steps=8123)
    assert FakeGarmin.instances[0].calls == ["login", "summary", "sleep"]


def test_session_reused_across_calls(tmp_path: Path) -> None:
    c = _client(tmp_path)
    c.fetch_daily("2026-11-24")
    c.fetch_activities("2026-11-24", "2026-11-24")
    assert len(FakeGarmin.instances) == 1


def test_no_token_no_creds_fails_clearly(tmp_path: Path) -> None:
    with pytest.raises(gc.GarminAuthError, match=r"garmin\.login"):
        _client(tmp_path, token=None).fetch_daily("2026-11-24")
    assert FakeGarmin.instances == []


def test_expired_token_relogs_from_credentials_and_stores_token(tmp_path: Path) -> None:
    c = _client(tmp_path, token="stale", creds=True)
    d = c.fetch_daily("2026-11-24")
    assert d.steps == 8123
    assert read_token(tmp_path / "token") == "fresh-token"
    assert FakeGarmin.instances[1].email == "a@b.c"


def test_login_from_credentials_works_when_the_token_cannot_be_saved(tmp_path: Path) -> None:
    # A read-only token directory (the container mount) must not turn a good login into a failure.
    c = gc.GarminClient(
        token_file=tmp_path / "missing-dir" / "sub" / "token",
        email="a@b.c",
        password="pw",
        factory=FakeGarmin,
    )
    (tmp_path / "missing-dir").write_text("a file, so mkdir fails")
    assert c.fetch_daily("2026-11-24").steps == 8123


def test_expired_token_without_credentials_marks_failed(tmp_path: Path) -> None:
    with pytest.raises(gc.GarminAuthError, match="expired"):
        _client(tmp_path, token="stale").fetch_daily("2026-11-24")


def test_relogin_only_once_per_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _client(tmp_path, token="stale", creds=True)
    orig = FakeGarmin.login

    def always_expired(self: FakeGarmin, tokenstore: str | None = None) -> None:
        orig(self, tokenstore)
        self.expired = True

    monkeypatch.setattr(FakeGarmin, "login", always_expired)
    with pytest.raises(gc.GarminAuthError):
        c.fetch_daily("2026-11-24")
    assert len(FakeGarmin.instances) == 2


def test_rate_limit_not_retried(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        FakeGarmin, "login", lambda self, tokenstore=None: setattr(self, "rate_limited", True)
    )
    with pytest.raises(gc.GarminRateLimitError):
        _client(tmp_path).fetch_activities("2026-11-24", "2026-11-24")
    assert len(FakeGarmin.instances) == 1
    assert FakeGarmin.instances[0].calls == ["activities"]


def test_missing_library_is_a_clear_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import builtins

    real = builtins.__import__

    def fake_import(name: str, *a: Any, **k: Any) -> Any:
        if name == "garminconnect":
            raise ImportError
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    c = gc.GarminClient(token_file=tmp_path / "t", email="a", password="b")
    with pytest.raises(gc.GarminError, match="garmin"):
        c.fetch_daily("2026-11-24")
