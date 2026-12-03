import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from homeserver import hubctl

TASKS = {
    "tasks": [
        {
            "id": "1",
            "content": "Buy milk",
            "due": "2026-12-04",
            "priority": 4,
            "project_id": "p",
            "labels": [],
        }
    ],
    "as_of": "2026-12-03T10:00:00Z",
    "stale": False,
}
RESPONSES = {
    "/today": {
        "date": "2026-12-03",
        "in_window": True,
        "weather": None,
        "items": [{"title": "Standup", "start": "2026-12-03T09:30:00"}],
        "tomorrow_preview": [],
        "sources": {},
    },
    "/brief": {"text": "Good morning."},
    "/what-next": {"guidance": "Watch Alien."},
    "/tasks": TASKS,
    "/server/health": {
        "status": "warn",
        "stale": False,
        "runway": [],
        "problems": [{"check": "disk", "level": "warn", "message": "80% full"}],
    },
    "/runway": [{"name": "domain", "days_left": 12.0, "renew_hint": "renew", "urgent": True}],
}
EXPECTED = {
    "today": "Standup",
    "brief": "Good morning.",
    "next": "Watch Alien.",
    "tasks": "Buy milk",
    "health": "80% full",
    "runway": "domain",
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = self.path.split("?")[0]
        if self.headers.get("Authorization") != "Bearer good":
            self.send_response(401)
            self.end_headers()
            return
        if path == "/slow":
            time.sleep(1.5)
        body = json.dumps(RESPONSES.get(path, {})).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def hub_url():
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def run(args, url, bearer="good", tmp_path=None):
    env = {"HUB_URL": url}
    if bearer:
        env["HUB_TOKEN"] = bearer
    cfg = (tmp_path or Path("/nonexistent")) / "config.toml"
    return hubctl.main(["--config", str(cfg), *args], env=env)


@pytest.mark.parametrize("cmd", list(EXPECTED))
def test_text_output(cmd, hub_url, capsys, tmp_path):
    assert run([cmd], hub_url, tmp_path=tmp_path) == 0
    assert EXPECTED[cmd] in capsys.readouterr().out


@pytest.mark.parametrize(
    "cmd,path", [("today", "/today"), ("runway", "/runway"), ("tasks", "/tasks")]
)
def test_json_is_raw(cmd, path, hub_url, capsys, tmp_path):
    assert run([cmd, "--json"], hub_url, tmp_path=tmp_path) == 0
    assert json.loads(capsys.readouterr().out) == RESPONSES[path]


def test_bad_token(hub_url, capsys, tmp_path):
    assert run(["today"], hub_url, bearer="bad", tmp_path=tmp_path) == 3
    assert "401" in capsys.readouterr().err


def test_unreachable(capsys, tmp_path):
    assert run(["today"], "http://127.0.0.1:1", tmp_path=tmp_path) == 1
    assert "unreachable" in capsys.readouterr().err


def test_timeout(hub_url, capsys, tmp_path):
    cfg = {"url": hub_url, "token": "good", "timeout": 0.2}
    with pytest.raises(hubctl.HubError) as err:
        hubctl.fetch(cfg, "/slow")
    assert err.value.code == 1
    assert "timed out" in str(err.value)


def test_config_file_and_env_override(hub_url, tmp_path, capsys):
    cfg = tmp_path / "config.toml"
    cfg.write_text(f'url = "{hub_url}"\ntoken = "bad"\n')
    cfg.chmod(0o600)
    assert hubctl.main(["--config", str(cfg), "brief"], env={}) == 3
    assert hubctl.main(["--config", str(cfg), "brief"], env={"HUB_TOKEN": "good"}) == 0
    assert "Good morning." in capsys.readouterr().out


def test_loose_permissions_refused(hub_url, tmp_path, capsys):
    cfg = tmp_path / "config.toml"
    cfg.write_text(f'url = "{hub_url}"\ntoken = "good"\n')
    cfg.chmod(0o644)
    assert hubctl.main(["--config", str(cfg), "brief"], env={}) == 2
    assert "permissions" in capsys.readouterr().err


class Counting(Handler):
    hits = 0

    def do_GET(self) -> None:
        Counting.hits += 1
        super().do_GET()


def _status(url, tmp_path, monkeypatch, now=1000.0):
    from datetime import datetime

    monkeypatch.setattr(hubctl, "_clock", lambda: now)
    monkeypatch.setattr(hubctl, "_now", lambda: datetime.fromisoformat("2026-12-03T09:00:00+00:00"))
    env = {"HUB_URL": url, "HUB_TOKEN": "good", "HUB_STATUS_CACHE": str(tmp_path / "c" / "status")}
    return hubctl.main(["--config", str(tmp_path / "x.toml"), "status-line"], env=env)


def test_status_line_cache_hit_expiry_and_fallback(capsys, tmp_path, monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), Counting)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    Counting.hits = 0
    assert _status(url, tmp_path, monkeypatch, 1000.0) == 0
    assert capsys.readouterr().out.strip() == "next: 09:30 Standup"
    assert _status(url, tmp_path, monkeypatch, 1030.0) == 0
    assert "Standup" in capsys.readouterr().out
    assert Counting.hits == 1
    assert _status(url, tmp_path, monkeypatch, 1061.0) == 0
    assert Counting.hits == 2
    capsys.readouterr()
    server.shutdown()
    server.server_close()
    assert _status(url, tmp_path, monkeypatch, 2000.0) == 0
    assert capsys.readouterr().out.strip() == "next: 09:30 Standup"


def test_status_line_error_without_cache_is_empty(capsys, tmp_path, monkeypatch):
    assert _status("http://127.0.0.1:1", tmp_path, monkeypatch) == 0
    assert capsys.readouterr().out == "\n"


def test_status_line_timeout_capped(hub_url, tmp_path, monkeypatch):
    seen = {}

    def fake_fetch(cfg, path, params=None):
        seen["t"] = cfg["timeout"]
        return {"items": [], "weather": {"temperature_c": 4.0}}

    monkeypatch.setattr(hubctl, "fetch", fake_fetch)
    assert _status(hub_url, tmp_path, monkeypatch) == 0
    assert seen["t"] == 2.0


@pytest.mark.parametrize("shell", ["bash", "zsh"])
def test_completion_lists_commands(shell, capsys):
    assert hubctl.main(["completion", shell]) == 0
    out = capsys.readouterr().out
    for cmd in [*EXPECTED, "status-line", "completion"]:
        assert cmd in out


def test_brief_short_is_first_line_only(hub_url, tmp_path, capsys, monkeypatch):
    monkeypatch.setitem(RESPONSES, "/brief", {"text": "Good morning.\nSecond line.\n"})
    assert run(["brief", "--short"], hub_url, tmp_path=tmp_path) == 0
    assert capsys.readouterr().out == "Good morning.\n"
