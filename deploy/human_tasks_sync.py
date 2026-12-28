#!/usr/bin/env python3
"""Turn open `needs-human` GitHub issues into Todoist tasks in the project "Homeserver".

Usage: human_tasks_sync.py [--apply]     (default: only print the plan, write nothing)

Only actions the owner can do right now become tasks: the issue must carry `needs-human` (label
`ready` confirms it is actionable despite dependency text, `waiting` holds it back), must not
be an idea or epic (those are decisions, not actions) and must not wait on an open issue
("Depends on #n" / "Blocked by #n"). A task is made once per issue (state file plus a
`gh-issue: #n` line in the task description, so a lost state never makes duplicates) and is closed
when its issue closes. Tasks are only ever made in the Todoist project named PROJECT_NAME.

Env: TODOIST_TOKEN (default: read from the server .env with sudo -n), GH_TOKEN (default: the
token file), HUMAN_TASKS_STATE (default ~/.local/state/human-tasks/state.json).
"""

import contextlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO = "Hebbe1234/HomeServer"
PROJECT_NAME = "Homeserver"
LABEL = "needs-human"
SKIP_LABELS = {
    "epic",
    "waiting",
}  # `waiting`: the owner cannot act yet
MARKER = re.compile(r"gh-issue: #(\d+)")
DEPENDENCY_LINE = re.compile(r"(?:depends on|blocked by)[^\n]*", re.IGNORECASE)
# Conditions we cannot check mechanically: stay out until the text is gone or the owner relabels.
CONDITION = re.compile(
    r"\b(only after|once the|after the (?:\w+ ){0,3}(?:are |is )?(?:merged|deployed|live))",
    re.IGNORECASE,
)

Action = tuple[Any, ...]


def _labels(issue: dict[str, Any]) -> set[str]:
    return {label["name"] for label in issue.get("labels", [])}


def doable(issue: dict[str, Any], open_numbers: set[int]) -> tuple[bool, str]:
    """Whether the owner can act on this issue today, with the reason when not."""
    labels = _labels(issue)
    if LABEL not in labels:
        return False, f"no {LABEL} label"
    if issue["title"].lstrip().lower().startswith("idea:"):
        return False, "an idea is a go/no-go decision, not an action"
    if labels & SKIP_LABELS:
        return False, "an epic is not an action"
    if "ready" in labels:  # confirmed actionable now: the dependency text is stale or optional
        return True, "ready"
    body = issue.get("body") or ""
    for line in DEPENDENCY_LINE.findall(body):
        refs = re.findall(r"#(\d+)", line)
        if not refs:
            return False, f"unclear dependency: {line.strip()[:60]}"
        for ref in refs:
            if int(ref) in open_numbers and int(ref) != issue["number"]:
                return False, f"blocked by open #{ref}"
    if (m := CONDITION.search(body)) is not None:
        return False, f"has a condition: {m.group(0)}"
    return True, "ok"


def task_text(issue: dict[str, Any]) -> tuple[str, str]:
    title = re.sub(r"^\s*human:\s*", "", issue["title"], flags=re.IGNORECASE).strip()
    title = title[:1].upper() + title[1:]
    n = issue["number"]
    return (
        f"{title} (#{n})",
        f"https://github.com/{REPO}/issues/{n}\n\ngh-issue: #{n}",
    )


def plan(
    issues: list[dict[str, Any]],
    open_numbers: set[int],
    state: dict[str, str],
    existing: dict[str, str],
) -> list[Action]:
    """create/adopt for new doable issues, close for tasks whose issue is no longer open."""
    actions: list[Action] = []
    for issue in sorted(issues, key=lambda i: i["number"]):
        key = str(issue["number"])
        if key in state or not doable(issue, open_numbers)[0]:
            continue
        if key in existing:
            actions.append(("adopt", issue["number"], existing[key]))
        else:
            actions.append(("create", issue["number"]))
    for key, task_id in sorted(state.items(), key=lambda kv: int(kv[0])):
        if int(key) not in open_numbers and task_id:
            actions.append(("close", int(key), task_id))
    return actions


def _request(method: str, url: str, token: str, body: dict[str, Any] | None = None) -> Any:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)  # noqa: S310
    req.add_header("Authorization", f"Bearer {token}")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as response:  # noqa: S310
        raw = response.read()
    return json.loads(raw) if raw else None


def _all_open_issues(gh: str) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    page = 1
    while True:
        url = f"https://api.github.com/repos/{REPO}/issues?state=open&per_page=100&page={page}"
        batch = _request("GET", url, gh)
        issues += [i for i in batch if "pull_request" not in i]
        if len(batch) < 100:
            return issues
        page += 1


def _todoist_token() -> str:
    token = os.environ.get("TODOIST_TOKEN")
    if token:
        return token
    out = subprocess.run(
        ["sudo", "-n", "grep", "-E", "^HOMESERVER_TODOIST_TOKEN=", "/opt/homeserver/.env"],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return out.strip().split("=", 1)[1]


def _github_token() -> str:
    return os.environ.get("GH_TOKEN") or Path.home().joinpath("GH_TOKEN.txt").read_text().strip()


def _results(data: Any) -> list[dict[str, Any]]:
    return data.get("results", []) if isinstance(data, dict) else data


def _project_id(td: str) -> str:
    matches = [
        p
        for p in _results(_request("GET", "https://api.todoist.com/api/v1/projects", td))
        if p["name"] == PROJECT_NAME
    ]
    if len(matches) != 1:
        sys.exit(
            f"expected exactly one Todoist project named {PROJECT_NAME!r}, found {len(matches)}"
        )
    return str(matches[0]["id"])


def main(argv: list[str]) -> int:
    apply = "--apply" in argv
    state_path = Path(
        os.environ.get("HUMAN_TASKS_STATE", Path.home() / ".local/state/human-tasks/state.json")
    )
    state: dict[str, str] = json.loads(state_path.read_text()) if state_path.exists() else {}
    gh, td = _github_token(), _todoist_token()
    project = _project_id(td)
    issues = _all_open_issues(gh)
    open_numbers = {i["number"] for i in issues}
    tasks = _results(
        _request("GET", f"https://api.todoist.com/api/v1/tasks?project_id={project}", td)
    )
    existing = {
        m.group(1): str(t["id"]) for t in tasks if (m := MARKER.search(t.get("description") or ""))
    }
    by_number = {i["number"]: i for i in issues}
    for action in plan([i for i in issues if LABEL in _labels(i)], open_numbers, state, existing):
        kind, number = action[0], action[1]
        if kind == "create":
            content, description = task_text(by_number[number])
            print(f"{'create' if apply else 'would create'}: {content}")
            if apply:
                made = _request(
                    "POST",
                    "https://api.todoist.com/api/v1/tasks",
                    td,
                    {"content": content, "description": description, "project_id": project},
                )
                state[str(number)] = str(made["id"])
        elif kind == "adopt":
            print(f"{'adopt' if apply else 'would adopt'}: #{number} -> task {action[2]}")
            state[str(number)] = action[2]
        elif kind == "close":
            print(f"{'close' if apply else 'would close'}: task of finished #{number}")
            if apply:
                # already completed or deleted by the owner is fine
                with contextlib.suppress(urllib.error.HTTPError):
                    _request("POST", f"https://api.todoist.com/api/v1/tasks/{action[2]}/close", td)
                del state[str(number)]
    if apply:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state, indent=1))
    skipped = [
        (i["number"], doable(i, open_numbers)[1])
        for i in issues
        if LABEL in _labels(i) and not doable(i, open_numbers)[0]
    ]
    for number, why in sorted(skipped):
        print(f"skipped #{number}: {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
