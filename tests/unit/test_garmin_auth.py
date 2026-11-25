# ruff: noqa: S105, S106, S107
import os
import stat
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from homeserver.core.config import Settings
from homeserver.sources.garmin import auth, login


def _settings(monkeypatch: pytest.MonkeyPatch, **env: str) -> Settings:
    monkeypatch.setenv("HOMESERVER_DATABASE_URL", "postgresql://u@h/db")
    monkeypatch.setenv("HOMESERVER_HOME_LAT", "55.68")
    monkeypatch.setenv("HOMESERVER_HOME_LON", "12.57")
    for key in ("EMAIL", "PASSWORD", "TOKEN_FILE"):
        monkeypatch.delenv(f"HOMESERVER_GARMIN_{key}", raising=False)
    for key, value in env.items():
        monkeypatch.setenv(f"HOMESERVER_GARMIN_{key}", value)
    return Settings(_env_file=None)  # type: ignore[call-arg]


def test_defaults_and_blank_is_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _settings(monkeypatch, EMAIL="", PASSWORD=" ")
    assert s.garmin_email is None
    assert s.garmin_password is None
    assert s.garmin_interval_minutes == 120
    assert s.garmin_max_age_minutes == 720
    assert s.garmin_token_file


def test_password_is_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _settings(monkeypatch, EMAIL="a@b.c", PASSWORD="hunter2")
    assert "hunter2" not in repr(s)


def test_disabled_without_token_or_credentials(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    s = _settings(monkeypatch, TOKEN_FILE=str(tmp_path / "missing"))
    assert auth.garmin_enabled(s) is False


def test_enabled_with_token_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "token"
    auth.write_token(path, "tok")
    s = _settings(monkeypatch, TOKEN_FILE=str(path))
    assert auth.garmin_enabled(s) is True


def test_enabled_with_credentials_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    s = _settings(monkeypatch, TOKEN_FILE=str(tmp_path / "x"), EMAIL="a@b.c", PASSWORD="pw")
    assert auth.garmin_enabled(s) is True


def test_email_alone_is_not_enough(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    s = _settings(monkeypatch, TOKEN_FILE=str(tmp_path / "x"), EMAIL="a@b.c")
    assert auth.garmin_enabled(s) is False


def test_empty_token_file_does_not_enable(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "token"
    path.write_text("  \n")
    assert auth.garmin_enabled(_settings(monkeypatch, TOKEN_FILE=str(path))) is False


def test_write_token_mode_600_and_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "token"
    auth.write_token(path, "secret-token")
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert auth.read_token(path) == "secret-token"


def test_write_token_tightens_existing_loose_file(tmp_path: Path) -> None:
    path = tmp_path / "token"
    path.write_text("old")
    path.chmod(0o644)
    auth.write_token(path, "new")
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert auth.read_token(path) == "new"


def test_read_token_missing_is_none(tmp_path: Path) -> None:
    assert auth.read_token(tmp_path / "nope") is None


def _fake_garminconnect(monkeypatch: pytest.MonkeyPatch, token: str = "TOKEN") -> MagicMock:
    client = MagicMock()
    client.client.dumps.return_value = token
    module = SimpleNamespace(Garmin=MagicMock(return_value=client))
    monkeypatch.setitem(sys.modules, "garminconnect", module)
    return module.Garmin  # type: ignore[no-any-return]


def test_login_helper_writes_token_without_printing_secrets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    garmin_cls = _fake_garminconnect(monkeypatch, token="SECRET-TOKEN-VALUE")
    monkeypatch.setattr("builtins.input", lambda *_: "me@example.com")
    monkeypatch.setattr("getpass.getpass", lambda *_: "pw-123")
    path = tmp_path / "token"
    assert login.main(["--token-file", str(path)]) == 0
    assert auth.read_token(path) == "SECRET-TOKEN-VALUE"
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    kwargs = garmin_cls.call_args.kwargs
    assert kwargs["email"] == "me@example.com"
    assert kwargs["password"] == "pw-123"
    assert callable(kwargs["prompt_mfa"])
    out = capsys.readouterr()
    for text in (out.out, out.err):
        assert "SECRET-TOKEN-VALUE" not in text
        assert "pw-123" not in text


def test_login_helper_failure_exits_nonzero_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    garmin_cls = _fake_garminconnect(monkeypatch)
    garmin_cls.return_value.login.side_effect = RuntimeError("bad pw-123")
    monkeypatch.setattr("builtins.input", lambda *_: "me@example.com")
    monkeypatch.setattr("getpass.getpass", lambda *_: "pw-123")
    path = tmp_path / "token"
    assert login.main(["--token-file", str(path)]) == 1
    assert not path.exists()
    captured = capsys.readouterr()
    assert "pw-123" not in captured.out + captured.err


def test_login_helper_without_library_gives_hint(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(sys.modules, "garminconnect", None)
    assert login.main(["--token-file", str(tmp_path / "t")]) == 1
    assert "garmin" in capsys.readouterr().err.lower()
