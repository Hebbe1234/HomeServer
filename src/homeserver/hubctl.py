"""`hub`: a small stdlib-only client for the HomeServer REST API.

Config: `~/.config/hub/config.toml` (`url`, `token`, optional `timeout`), which must not be
readable by group or others (mode 600). `HUB_URL`, `HUB_TOKEN` and `HUB_TIMEOUT` override it.
Exit codes: 0 ok, 1 hub unreachable or timed out, 2 usage/config error, 3 hub rejected the
request (401/403/other HTTP error).
"""

import argparse
import json
import os
import stat
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

DEFAULT_URL = "http://localhost:8000"
DEFAULT_TIMEOUT = 10.0
EXIT_OK, EXIT_UNREACHABLE, EXIT_CONFIG, EXIT_HTTP = 0, 1, 2, 3


class HubError(Exception):
    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


def default_config_path() -> Path:
    return Path.home() / ".config" / "hub" / "config.toml"


def load_config(path: Path, env: dict[str, str]) -> dict[str, Any]:
    cfg: dict[str, Any] = {}
    if path.exists():
        if stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise HubError(
                f"refusing to read {path}: permissions too wide, run chmod 600 {path}",
                EXIT_CONFIG,
            )
        try:
            cfg = tomllib.loads(path.read_text())
        except (tomllib.TOMLDecodeError, OSError) as exc:
            raise HubError(f"cannot read {path}: {exc}", EXIT_CONFIG) from exc
    url = env.get("HUB_URL") or cfg.get("url") or DEFAULT_URL
    token = env.get("HUB_TOKEN") or cfg.get("token")
    raw_timeout = env.get("HUB_TIMEOUT") or cfg.get("timeout") or DEFAULT_TIMEOUT
    try:
        timeout = float(raw_timeout)
    except (TypeError, ValueError) as exc:
        raise HubError(f"invalid timeout: {raw_timeout!r}", EXIT_CONFIG) from exc
    return {"url": str(url).rstrip("/"), "token": token, "timeout": timeout}


def fetch(cfg: dict[str, Any], path: str, params: dict[str, str] | None = None) -> Any:
    if not cfg["url"].startswith(("http://", "https://")):
        raise HubError(f"invalid url: {cfg['url']}", EXIT_CONFIG)
    url = cfg["url"] + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = {"Accept": "application/json"}
    if cfg["token"]:
        headers["Authorization"] = f"Bearer {cfg['token']}"
    req = urllib.request.Request(url, headers=headers)  # noqa: S310 - scheme checked above
    try:
        with urllib.request.urlopen(req, timeout=cfg["timeout"]) as resp:  # noqa: S310
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise HubError(
                "hub rejected the token (401): check HUB_TOKEN or config", EXIT_HTTP
            ) from exc
        if exc.code == 403:
            raise HubError("token not allowed to do this (403)", EXIT_HTTP) from exc
        raise HubError(f"hub returned HTTP {exc.code} for {path}", EXIT_HTTP) from exc
    except TimeoutError as exc:
        raise HubError(f"hub timed out after {cfg['timeout']:g}s", EXIT_UNREACHABLE) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise HubError(f"hub timed out after {cfg['timeout']:g}s", EXIT_UNREACHABLE) from exc
        raise HubError(f"hub unreachable at {cfg['url']}: {exc.reason}", EXIT_UNREACHABLE) from exc
    except (OSError, ValueError) as exc:
        raise HubError(f"bad response from hub: {exc}", EXIT_UNREACHABLE) from exc


def _item_line(item: dict[str, Any]) -> str:
    when = item.get("start") or ""
    return f"  {when[11:16] if 'T' in when else when:<6}{item['title']}".rstrip()


def fmt_today(d: dict[str, Any]) -> str:
    lines = [f"Today {d['date']}"]
    w = d.get("weather")
    if w:
        lines.append(f"Weather: {w.get('temperature_c')} C")
    items = d.get("items") or []
    lines += [_item_line(i) for i in items] or ["  nothing scheduled"]
    if d.get("tomorrow_preview"):
        lines.append("Tomorrow:")
        lines += [_item_line(i) for i in d["tomorrow_preview"]]
    return "\n".join(lines)


def fmt_brief(d: dict[str, Any]) -> str:
    return str(d.get("text") or "").strip() or "no brief available"


def fmt_next(d: dict[str, Any]) -> str:
    return str(d.get("guidance") or "").strip() or "no suggestion available"


def fmt_tasks(d: dict[str, Any]) -> str:
    tasks = d.get("tasks") or []
    if not tasks:
        return "no open tasks"
    lines = [
        f"p{t['priority']}  {t['content']}" + (f"  (due {t['due']})" if t.get("due") else "")
        for t in tasks
    ]
    if d.get("stale"):
        lines.append("(task data is stale)")
    return "\n".join(lines)


def fmt_runway(items: list[dict[str, Any]]) -> str:
    if not items:
        return "nothing on the runway"
    lines = []
    for i in items:
        days = "?" if i.get("days_left") is None else f"{i['days_left']:g}d"
        flag = " !" if i.get("urgent") else ""
        lines.append(f"{i['name']:<24}{days:>7}{flag}  {i.get('renew_hint', '')}".rstrip())
    return "\n".join(lines)


def fmt_health(d: dict[str, Any]) -> str:
    lines = [f"Server: {d['status']}"]
    lines += [f"  [{p['level']}] {p['check']}: {p['message']}" for p in d.get("problems") or []]
    if d.get("stale"):
        lines.append("  (health data is stale)")
    if d.get("runway"):
        lines.append("Runway:")
        lines += ["  " + ln for ln in fmt_runway(d["runway"]).splitlines()]
    return "\n".join(lines)


COMMANDS: dict[str, tuple[str, Callable[[Any], str]]] = {
    "today": ("/today", fmt_today),
    "brief": ("/brief", fmt_brief),
    "next": ("/what-next", fmt_next),
    "tasks": ("/tasks", fmt_tasks),
    "health": ("/server/health", fmt_health),
    "runway": ("/runway", fmt_runway),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hub", description="Query the HomeServer hub.")
    parser.add_argument(
        "--config", type=Path, help="config file (default ~/.config/hub/config.toml)"
    )
    parser.add_argument("--timeout", type=float, help="request timeout in seconds")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in COMMANDS:
        p = sub.add_parser(name)
        p.add_argument("--json", action="store_true", help="print the raw JSON response")
        if name == "next":
            p.add_argument("--kind", choices=["film", "book"], default="film")
            p.add_argument("--minutes", type=int)
            p.add_argument("--mood")
    return parser


def main(argv: Sequence[str] | None = None, env: dict[str, str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        cfg = load_config(
            args.config or default_config_path(), dict(os.environ if env is None else env)
        )
        if args.timeout is not None:
            cfg["timeout"] = args.timeout
        path, formatter = COMMANDS[args.command]
        params: dict[str, str] | None = None
        if args.command == "next":
            params = {"kind": args.kind}
            if args.minutes is not None:
                params["minutes"] = str(args.minutes)
            if args.mood:
                params["mood"] = args.mood
        data = fetch(cfg, path, params)
    except HubError as exc:
        print(f"hub: {exc}", file=sys.stderr)
        return exc.code
    print(json.dumps(data, indent=2) if args.json else formatter(data))
    return EXIT_OK


def entrypoint() -> None:
    sys.exit(main())
