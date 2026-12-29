"""`hub`: a small stdlib-only client for the HomeServer REST API.

Config: `~/.config/hub/config.toml` (`url`, `token`, optional `timeout`), which must not be
readable by group or others (mode 600). `HUB_URL`, `HUB_TOKEN` and `HUB_TIMEOUT` override it.
Exit codes: 0 ok, 1 hub unreachable or timed out, 2 usage/config error, 3 hub rejected the
request (401/403/other HTTP error).

`hub status-line` prints one line (`next: 14:00 dentist | 4C`) cached 60 s in
`~/.cache/hub/status` (override with `HUB_STATUS_CACHE`); on error it prints the stale cache
or an empty line, always exits 0 and waits at most 2 s. tmux: `set -g status-right
'#(hub status-line)'`. Completion: `eval "$(hub completion bash)"` (or `zsh`).
"""

import argparse
import json
import os
import stat
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

DEFAULT_URL = "http://localhost:8000"
DEFAULT_TIMEOUT = 10.0
EXIT_OK, EXIT_UNREACHABLE, EXIT_CONFIG, EXIT_HTTP = 0, 1, 2, 3
EXIT_UNKNOWN_IMPACT = 3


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


STATUS_TTL = 60.0
STATUS_TIMEOUT = 2.0
COMMAND_NAMES = (
    "today",
    "brief",
    "next",
    "tasks",
    "health",
    "runway",
    "status-line",
    "completion",
    "impacted",
)


def _clock() -> float:
    return time.time()


def _now() -> datetime:
    return datetime.now().astimezone()


def default_status_cache() -> Path:
    return Path.home() / ".cache" / "hub" / "status"


def fmt_status_line(d: dict[str, Any], now: datetime) -> str:
    parts: list[str] = []
    upcoming: list[tuple[datetime, str]] = []
    for item in d.get("items") or []:
        try:
            start = datetime.fromisoformat(item.get("start") or "")
        except ValueError:
            continue
        if "T" not in (item.get("start") or ""):
            continue
        if start.tzinfo is None:
            start = start.replace(tzinfo=now.tzinfo)
        if start >= now:
            upcoming.append((start, str(item["title"])))
    if upcoming:
        start, title = min(upcoming)
        parts.append(f"next: {start:%H:%M} {title}")
    temp = (d.get("weather") or {}).get("temperature_c")
    if temp is not None:
        parts.append(f"{temp:g}C")
    return " | ".join(parts)


def status_line(cfg: dict[str, Any], cache: Path) -> str:
    """Cached one-line status; never raises, falls back to the stale cache or empty."""
    stale = ""
    try:
        entry = json.loads(cache.read_text())
        stale = str(entry["line"])
        if 0 <= _clock() - float(entry["ts"]) < STATUS_TTL:
            return stale
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        fast = {**cfg, "timeout": min(float(cfg["timeout"]), STATUS_TIMEOUT)}
        line = fmt_status_line(fetch(fast, "/today"), _now())
    except (HubError, AttributeError, TypeError, KeyError):
        return stale
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"ts": _clock(), "line": line}))
    except OSError:
        pass
    return line


BASH_COMPLETION = """_hub() {
    local cur="${COMP_WORDS[COMP_CWORD]}"
    if [ "$COMP_CWORD" -eq 1 ]; then
        COMPREPLY=( $(compgen -W "%(cmds)s" -- "$cur") )
    elif [ "${COMP_WORDS[1]}" = "completion" ]; then
        COMPREPLY=( $(compgen -W "bash zsh" -- "$cur") )
    else
        COMPREPLY=( $(compgen -W "--json --help" -- "$cur") )
    fi
}
complete -F _hub hub
"""

ZSH_COMPLETION = """#compdef hub
_hub() {
    if (( CURRENT == 2 )); then
        compadd -- %(cmds)s
    elif [[ $words[2] == completion ]]; then
        compadd -- bash zsh
    else
        compadd -- --json --help
    fi
}
compdef _hub hub
"""


def completion_script(shell: str) -> str:
    template = BASH_COMPLETION if shell == "bash" else ZSH_COMPLETION
    return template % {"cmds": " ".join(COMMAND_NAMES)}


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
    sub.add_parser("status-line", help="one cached line for tmux/prompt")
    comp = sub.add_parser("completion", help="print a shell completion script")
    comp.add_argument("shell", choices=["bash", "zsh"])
    imp = sub.add_parser("impacted", help="tests and checks a git diff can touch")
    imp.add_argument("--base", default="origin/master")
    imp.add_argument("--map", type=Path, help="impact map JSON (default $HUB_IMPACT_MAP)")
    imp.add_argument("--stats", action="store_true", help="weekly hit rate and misses")
    for name in COMMANDS:
        p = sub.add_parser(name)
        p.add_argument("--json", action="store_true", help="print the raw JSON response")
        if name == "brief":
            p.add_argument("--short", action="store_true", help="only the first line")
        if name == "next":
            p.add_argument("--kind", choices=["film", "book"], default="film")
            p.add_argument("--minutes", type=int)
            p.add_argument("--mood")
    return parser


def git_changed_files(base: str) -> list[str]:
    """Committed changes since ``base`` plus staged, unstaged and untracked files."""
    commands = (
        ["git", "diff", "--name-only", f"{base}...HEAD"],
        ["git", "diff", "--name-only", "HEAD"],
        ["git", "ls-files", "--others", "--exclude-standard"],
    )
    names: dict[str, None] = {}
    for cmd in commands:
        out = subprocess.run(cmd, capture_output=True, text=True, check=True)  # noqa: S603
        names.update(dict.fromkeys(out.stdout.split()))
    return list(names)


def run_impacted(args: argparse.Namespace, env: dict[str, str], git_diff: Any) -> int:
    from homeserver.impact import impacted, load_map

    if args.stats:
        from datetime import UTC, datetime

        from homeserver.impact_tools import agent_run_seconds, read_runs, stats_line

        state = Path(env.get("HUB_IMPACT_DIR") or Path.home() / ".local/state/hub-impact")
        now = datetime.now(UTC)
        log_dir = Path(env.get("HUB_AGENT_LOG_DIR", "/var/log/homeserver-agents"))
        print(
            stats_line(read_runs(state / "impact-runs.jsonl"), agent_run_seconds(log_dir, now), now)
        )
        return EXIT_OK
    map_path = args.map or (Path(env["HUB_IMPACT_MAP"]) if env.get("HUB_IMPACT_MAP") else None)
    try:
        changed = git_diff(args.base)
    except (OSError, subprocess.CalledProcessError):
        print(
            f"hub impacted: cannot diff against {args.base}. Run it inside a git repository"
            " (your HomeServer checkout) that has that base.",
            file=sys.stderr,
        )
        return EXIT_CONFIG
    res = impacted(changed, load_map(map_path) if map_path else None)
    for t in res.tests:
        print(t)
    for p in res.python_paths:
        print(f"ruff: {p}")
        print(f"mypy: {p}")
    for c in res.web_checks:
        print(f"web: {c}")
    if res.unknown:
        for reason in res.reasons:
            print(f"reason: {reason}")
        print("unknown: run the full suite")
        return EXIT_UNKNOWN_IMPACT
    return EXIT_OK


def main(
    argv: Sequence[str] | None = None,
    env: dict[str, str] | None = None,
    git_diff: Callable[[str], list[str]] = git_changed_files,
) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "impacted":
        return run_impacted(args, dict(os.environ if env is None else env), git_diff)
    if args.command == "completion":
        print(completion_script(args.shell), end="")
        return EXIT_OK
    try:
        cfg = load_config(
            args.config or default_config_path(), dict(os.environ if env is None else env)
        )
        if args.timeout is not None:
            cfg["timeout"] = args.timeout
        if args.command == "status-line":
            cache = Path((env if env is not None else os.environ).get("HUB_STATUS_CACHE", ""))
            print(status_line(cfg, cache if str(cache) != "." else default_status_cache()))
            return EXIT_OK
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
    if args.json:
        print(json.dumps(data, indent=2))
    elif getattr(args, "short", False):
        print(formatter(data).splitlines()[0])
    else:
        print(formatter(data))
    return EXIT_OK


def entrypoint() -> None:
    sys.exit(main())
