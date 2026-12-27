"""Build and audit the impact map (#1745, see docs/impact-map.md).

``deploy/impact-map-build.sh`` calls this module: it turns a coverage-contexts JSON into
the map, finds failing tests the map did not select (misses) and keeps run records that
``hub impacted --stats`` summarises.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from homeserver.impact import impacted, load_map

_FAILED = re.compile(r"^(?:FAILED|ERROR) (\S+?\.py)")
_MARK = re.compile(r"^== (\S+) (start|exit)\b")


def map_from_coverage(cov: dict[str, Any]) -> dict[str, Any]:
    files: dict[str, list[str]] = {}
    for path, info in cov.get("files", {}).items():
        tests: set[str] = set()
        for contexts in info.get("contexts", {}).values():
            tests.update(c.split("::")[0] for c in contexts if c)
        files[path] = sorted(tests)
    return {"files": files}


def parse_failed(text: str) -> list[str]:
    found = {m.group(1) for line in text.splitlines() if (m := _FAILED.match(line))}
    return sorted(found)


def find_misses(
    failing: list[str], commits: list[tuple[str, list[str]]], impact_map: dict[str, Any] | None
) -> tuple[int, list[dict[str, str]]]:
    """Return (caught, misses): failing test files the map did (not) select for the commits."""
    if not failing or not commits:
        return 0, []
    results = [(sha, impacted(files, impact_map)) for sha, files in commits]
    if any(r.unknown for _, r in results):
        return len(failing), []  # the agents would have run the full suite
    selected = {t for _, r in results for t in r.tests}
    caught = sum(1 for t in failing if t in selected)
    misses = [
        {
            "commit": sha,
            "test": t,
            "reason": "not selected for " + ", ".join(r.python_paths or ["(no source file)"]),
        }
        for t in failing
        if t not in selected
        for sha, r in results
    ]
    return caught, misses


def agent_run_seconds(log_dir: Path, now: datetime, days: int = 7) -> list[float]:
    out: list[float] = []
    for log in sorted(log_dir.glob("run-*.log")):
        marks: dict[str, datetime] = {}
        try:
            for line in log.read_text(errors="replace").splitlines():
                if m := _MARK.match(line):
                    marks.setdefault(m.group(2), datetime.fromisoformat(m.group(1)))
        except (OSError, ValueError):
            continue
        if "start" in marks and "exit" in marks and marks["start"] >= now - timedelta(days=days):
            out.append((marks["exit"] - marks["start"]).total_seconds())
    return out


def stats_line(runs: list[dict[str, Any]], run_seconds: list[float], now: datetime) -> str:
    recent = [r for r in runs if datetime.fromisoformat(r["at"]) >= now - timedelta(days=7)]
    if not recent:
        return "impact map: no builds in the last 7 days"
    caught = sum(int(r["caught"]) for r in recent)
    missed = sum(int(r["missed"]) for r in recent)
    rate = round(100 * caught / (caught + missed)) if caught + missed else 100
    full_min = float(recent[-1]["full_seconds"]) / 60
    avg_min = sum(run_seconds) / len(run_seconds) / 60 if run_seconds else 0.0
    saved = max(0, round(full_min - avg_min))
    return (
        f"impact map, last 7 days: hit rate {rate}%, {missed} misses, "
        f"~{saved} min saved per autopilot run"
    )


def read_runs(path: Path) -> list[dict[str, Any]]:
    try:
        return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    except (OSError, ValueError):
        return []


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="impact_tools")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build-map", help="coverage JSON in, impact map JSON out")
    b.add_argument("coverage_json", type=Path)
    b.add_argument("out", type=Path)
    a = sub.add_parser("audit", help="append misses and a run record after a full run")
    a.add_argument("--state-dir", type=Path, required=True)
    a.add_argument("--old-map", type=Path, required=True)
    a.add_argument("--test-log", type=Path, required=True)
    a.add_argument("--full-seconds", type=float, required=True)
    a.add_argument("--commits", type=Path, required=True, help="lines: sha file file ...")
    args = p.parse_args(argv)
    if args.cmd == "build-map":
        data = json.loads(args.coverage_json.read_text())
        args.out.write_text(json.dumps(map_from_coverage(data)))
        return 0
    commits = [
        (parts[0], parts[1:])
        for line in args.commits.read_text().splitlines()
        if (parts := line.split())
    ]
    failing = parse_failed(args.test_log.read_text(errors="replace"))
    caught, misses = find_misses(failing, commits, load_map(args.old_map))
    args.state_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat()
    with (args.state_dir / "impact-misses.jsonl").open("a") as f:
        for m in misses:
            f.write(json.dumps({"at": now, **m}) + "\n")
    rec = {"at": now, "full_seconds": args.full_seconds, "caught": caught, "missed": len(misses)}
    with (args.state_dir / "impact-runs.jsonl").open("a") as f:
        f.write(json.dumps(rec) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
