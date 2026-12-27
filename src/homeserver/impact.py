"""Impact map: which tests and checks can a diff touch (#1744, spike: docs/impact-map.md).

The map is a JSON file ``{"files": {"src/homeserver/x.py": ["tests/test_x.py", ...]}}``
built from a coverage-contexts run. ``impacted`` is pure; anything it cannot vouch
for is reported as ``unknown`` and the caller runs the full suite.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SRC_PREFIX = "src/homeserver/"
ALWAYS_FULL_NAMES = {
    "pyproject.toml",
    "uv.lock",
    "Dockerfile",
    "alembic.ini",
    "tests/conftest.py",
    "tests/helpers.py",
}
ALWAYS_FULL_SUFFIXES = (".sql",)
ALWAYS_FULL_PARTS = ("/migrations/", "/grafana/", "docker-compose", "compose.")
DOC_SUFFIXES = (".md", ".txt")
BUILD_HINT = "no impact map: build it (docs/impact-map.md) and pass --map or set HUB_IMPACT_MAP"


@dataclass
class Result:
    tests: list[str] = field(default_factory=list)
    python_paths: list[str] = field(default_factory=list)
    web_checks: list[str] = field(default_factory=list)
    unknown: bool = False
    reasons: list[str] = field(default_factory=list)


def load_map(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        return None
    return data


def _always_full(f: str) -> bool:
    if f in ALWAYS_FULL_NAMES:
        return True
    if f.endswith(ALWAYS_FULL_SUFFIXES):
        return True
    return any(p in f"/{f}" for p in ALWAYS_FULL_PARTS) or f.startswith(".github/")


def impacted(changed_files: list[str], impact_map: dict[str, Any] | None) -> Result:
    r = Result()
    tests: set[str] = set()
    web: list[str] = []
    for f in sorted(set(changed_files)):
        if _always_full(f):
            r.unknown = True
            r.reasons.append(f"{f}: always runs the full suite")
        elif f.startswith("web/"):
            web.append(f)
        elif f.startswith("tests/") and f.endswith(".py"):
            tests.add(f)
        elif f.startswith(SRC_PREFIX) and f.endswith(".py"):
            if impact_map is None:
                r.unknown = True
                r.reasons.append(f"{f}: {BUILD_HINT}")
                continue
            hit = impact_map["files"].get(f)
            if hit is None:
                r.unknown = True
                r.reasons.append(f"{f}: not in the impact map (new file or map out of date)")
            else:
                tests.update(hit)
                r.python_paths.append(f)
        elif f.endswith(DOC_SUFFIXES):
            continue
        else:
            r.unknown = True
            r.reasons.append(f"{f}: not covered by the impact map")
    r.tests = sorted(tests)
    if web:
        r.web_checks = ["npx tsc --noEmit", "npx eslint " + " ".join(web)]
    return r
