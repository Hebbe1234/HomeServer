"""Reads the daily Docker ledger written by deploy/squeeze-sample.sh (numbers, container names)."""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

FILE_NAME = "squeeze-docker.json"
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")  # a container name, never a path or command


def _count(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        return None
    return int(value)


def read_ledger(directory: Path) -> tuple[datetime, dict[str, Any]] | None:
    """(sampled_at, payload) of the ledger file, or None when it is missing or malformed.

    The payload keeps only `build_cache_bytes`, `build_cache_reclaimable_bytes` and
    `containers` ({name, mem_bytes, mem_limit_bytes}); anything else in the file is dropped.
    """
    try:
        raw = json.loads((directory / FILE_NAME).read_text())
        sampled = datetime.fromisoformat(str(raw["sampled_at"]).replace("Z", "+00:00"))
        cache = raw["build_cache"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if sampled.tzinfo is None or not isinstance(cache, dict):
        return None
    containers: list[dict[str, Any]] = []
    for c in raw.get("containers") or []:
        if not isinstance(c, dict):
            continue
        name, used, limit = (
            c.get("name"),
            _count(c.get("mem_bytes")),
            _count(c.get("mem_limit_bytes")),
        )
        if isinstance(name, str) and NAME.match(name) and used is not None and limit is not None:
            containers.append({"name": name, "mem_bytes": used, "mem_limit_bytes": limit})
    return sampled, {
        "build_cache_bytes": _count(cache.get("bytes")),
        "build_cache_reclaimable_bytes": _count(cache.get("reclaimable_bytes")),
        "containers": containers,
    }
