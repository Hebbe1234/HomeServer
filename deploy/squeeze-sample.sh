#!/usr/bin/env bash
# Daily Docker ledger for the Squeeze gauge: writes squeeze-docker.json (atomic rename) into SQUEEZE_DIR.
# Numbers and container names only (no command lines, paths or env): `docker system df` totals, the
# `docker buildx du` build cache (total and reclaimable bytes), and per-container memory use and limit
# from `docker stats --no-stream`. The app cannot call Docker, so it reads this file through a read-only
# mount (HOMESERVER_SQUEEZE_DIR in .env; unset means the squeeze ledger is idle).
# Env: SQUEEZE_DIR (default /var/lib/homeserver-squeeze), SQUEEZE_OWNER (default 10001:10001; chowned when root).
# Install once:  sudo install -d -o 10001 -g 10001 -m 755 /var/lib/homeserver-squeeze
# Cron, daily at 03:40 (needs docker access, so root like claude-usage-sync):
#   40 3 * * * sudo -n /opt/homeserver/deploy/squeeze-sample.sh
# Output keys: sampled_at, system_df[{type,size_bytes,reclaimable_bytes}], build_cache{bytes,reclaimable_bytes},
# containers[{name,mem_bytes,mem_limit_bytes}].
set -euo pipefail

dir="${SQUEEZE_DIR:-/var/lib/homeserver-squeeze}"
[ -d "$dir" ] || { echo "squeeze directory not found: $dir" >&2; exit 1; }

df_out=$(docker system df --format '{{json .}}')
du_out=$(docker buildx du)
stats_out=$(docker stats --no-stream --format '{{json .}}')

tmp=$(mktemp "$dir/.squeeze-docker.XXXXXX")
trap 'rm -f "$tmp"' EXIT

DF_OUT="$df_out" DU_OUT="$du_out" STATS_OUT="$stats_out" python3 -I - >"$tmp" <<'PY'
import json
import os
import re
from datetime import UTC, datetime

UNITS = {"b": 1, "kb": 1000, "mb": 1000**2, "gb": 1000**3, "tb": 1000**4,
         "kib": 1024, "mib": 1024**2, "gib": 1024**3, "tib": 1024**4}


def to_bytes(text: str) -> int:
    m = re.match(r"\s*([0-9.]+)\s*([A-Za-z]*)", text or "")
    if not m:
        return 0
    return int(float(m.group(1)) * UNITS.get(m.group(2).lower() or "b", 1))


def lines(name: str):
    return [ln for ln in os.environ.get(name, "").splitlines() if ln.strip()]


system_df = []
for ln in lines("DF_OUT"):
    row = json.loads(ln)
    system_df.append({
        "type": str(row.get("Type", "")),
        "size_bytes": to_bytes(str(row.get("Size", ""))),
        "reclaimable_bytes": to_bytes(str(row.get("Reclaimable", ""))),
    })

cache = {"bytes": 0, "reclaimable_bytes": 0}
for ln in lines("DU_OUT"):
    m = re.match(r"^(Reclaimable|Total):\s*(\S+)", ln)
    if m:
        cache["reclaimable_bytes" if m.group(1) == "Reclaimable" else "bytes"] = to_bytes(m.group(2))

containers = []
for ln in lines("STATS_OUT"):
    row = json.loads(ln)
    used, _, limit = str(row.get("MemUsage", "")).partition("/")
    containers.append({
        "name": str(row.get("Name", "")),
        "mem_bytes": to_bytes(used),
        "mem_limit_bytes": to_bytes(limit),
    })

print(json.dumps({
    "sampled_at": datetime.now(UTC).isoformat(),
    "system_df": system_df,
    "build_cache": cache,
    "containers": containers,
}))
PY

chmod 644 "$tmp"
if [ "$(id -u)" -eq 0 ]; then
  chown "${SQUEEZE_OWNER:-10001:10001}" "$tmp" || true
fi
mv -f "$tmp" "$dir/squeeze-docker.json"
trap - EXIT
