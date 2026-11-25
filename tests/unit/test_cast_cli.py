import sys
import types
from typing import Any

import pytest

from homeserver import cast_cli
from homeserver.core.config import Settings


class FakeCast:
    def __init__(self, starts: bool = True) -> None:
        self.app_id: str | None = None
        self.started: list[str] = []
        self.quit_called = False
        self.disconnected = False
        self._starts = starts

    def wait(self, timeout: float | None = None) -> None:
        pass

    def start_app(self, app_id: str) -> None:
        self.started.append(app_id)
        if self._starts:
            self.app_id = app_id

    def quit_app(self) -> None:
        self.quit_called = True

    def disconnect(self) -> None:
        self.disconnected = True


class FakeBrowser:
    stopped = False

    def stop_discovery(self) -> None:
        self.stopped = True


def install_fake(monkeypatch: pytest.MonkeyPatch, found: FakeCast | None) -> dict[str, Any]:
    calls: dict[str, Any] = {}
    module = types.ModuleType("pychromecast")

    def get_listed_chromecasts(friendly_names: list[str], timeout: float = 5) -> Any:
        calls["names"] = friendly_names
        return ([found] if found else []), FakeBrowser()

    def get_chromecast_from_host(host: tuple[Any, ...]) -> FakeCast:
        calls["host"] = host
        return found or FakeCast()

    module.get_listed_chromecasts = get_listed_chromecasts  # type: ignore[attr-defined]
    module.get_chromecast_from_host = get_chromecast_from_host  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pychromecast", module)
    return calls


def settings(**kw: Any) -> Settings:
    return Settings(
        database_url="postgresql+psycopg://u:p@localhost/db",
        home_lat=1,
        home_lon=2,
        **kw,
    )


def test_show_launches_the_app_id_and_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    cast = FakeCast()
    calls = install_fake(monkeypatch, cast)
    code = cast_cli.main(["cast", "show", "Kitchen"], settings(cast_app_id="ABC123"))
    assert code == 0
    assert calls["names"] == ["Kitchen"]
    assert cast.started == ["ABC123"]
    assert cast.disconnected


def test_quit_stops_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    cast = FakeCast()
    install_fake(monkeypatch, cast)
    assert cast_cli.main(["cast", "quit", "Kitchen"], settings(cast_app_id="ABC123")) == 0
    assert cast.quit_called


def test_not_found_exits_non_zero(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    install_fake(monkeypatch, None)
    assert cast_cli.main(["cast", "show", "Nope"], settings(cast_app_id="ABC123")) == 1
    assert "Nope" in capsys.readouterr().err


def test_falls_back_to_configured_host(monkeypatch: pytest.MonkeyPatch) -> None:
    cast = FakeCast()
    calls = install_fake(monkeypatch, None)
    monkeypatch.setattr(cast_cli, "_from_host", lambda module, name, host: cast)
    s = settings(cast_app_id="ABC123", cast_devices="Kitchen=10.0.0.135, Bedroom=10.0.0.165")
    assert cast_cli.main(["cast", "show", "Bedroom"], s) == 0
    assert cast.started == ["ABC123"]
    assert "names" in calls


def test_app_that_never_starts_exits_non_zero(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    install_fake(monkeypatch, FakeCast(starts=False))
    monkeypatch.setattr(cast_cli, "START_TIMEOUT_S", 0.05)
    assert cast_cli.main(["cast", "show", "Kitchen"], settings(cast_app_id="ABC123")) == 1
    assert "did not start" in capsys.readouterr().err


def test_missing_app_id_exits_non_zero(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    install_fake(monkeypatch, FakeCast())
    assert cast_cli.main(["cast", "show", "Kitchen"], settings()) == 1
    assert "HOMESERVER_CAST_APP_ID" in capsys.readouterr().err


def test_missing_pychromecast_is_explained(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(sys.modules, "pychromecast", None)
    assert cast_cli.main(["cast", "quit", "Kitchen"], settings(cast_app_id="X")) == 1
    assert "--extra cast" in capsys.readouterr().err
