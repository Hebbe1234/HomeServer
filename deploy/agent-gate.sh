#!/usr/bin/env bash
# Traffic light for the cron agents: agent-gate.sh <agent>
# Prints one line "green|amber|red <reason>"; exit 0 for green/amber-allowed, 1 for red or a skipped amber.
# red:   memory pressure above GATE_PSI_RED, swap above GATE_SWAP_RED with MemAvailable under
#        GATE_AVAIL_RED_MB, or a deploy in progress (DEPLOY_LOCK held).
# amber: pressure above GATE_PSI_AMBER, swap above GATE_SWAP_AMBER (default 100, so off), or GATE_CLAUDE_AMBER+ running
#        claude processes. Light agents (AGENT_GATE_LIGHT) still run; heavy ones skip.
# AGENT_GATE_ALWAYS agents treat red as green. Every non-green decision is appended to
# $AGENT_LOG_DIR/gate-skips.log as "<ISO time> skip <agent> <level> <reason>".
# Optional token budget: when AGENT_GATE_BUDGET_URL is set (e.g. http://127.0.0.1:8000/agent-gate/budget)
# the hub's verdict is fetched with curl --max-time 2 and the worse of the two lights wins; an
# unreachable hub or unreadable JSON counts as green.
# Test overrides: PROC_DIR, DEPLOY_LOCK, PGREP, CURL.
set -uo pipefail

agent=${1:-}
[ -n "$agent" ] || { echo "usage: agent-gate.sh <agent>" >&2; exit 2; }

PROC_DIR=${PROC_DIR:-/proc}
DEPLOY_LOCK=${DEPLOY_LOCK:-/opt/homeserver/.deploy.lock}
PGREP=${PGREP:-pgrep}
CURL=${CURL:-curl}
AGENT_GATE_BUDGET_URL=${AGENT_GATE_BUDGET_URL:-}
GATE_PSI_RED=${GATE_PSI_RED:-25}
GATE_PSI_AMBER=${GATE_PSI_AMBER:-10}
GATE_SWAP_RED=${GATE_SWAP_RED:-90}
GATE_SWAP_AMBER=${GATE_SWAP_AMBER:-100}  # 100 = off: swap stays full of cold pages; PSI and MemAvailable judge pressure
GATE_AVAIL_RED_MB=${GATE_AVAIL_RED_MB:-300}
GATE_CLAUDE_AMBER=${GATE_CLAUDE_AMBER:-2}
AGENT_GATE_LIGHT=${AGENT_GATE_LIGHT:-janitor merger}
AGENT_GATE_ALWAYS=${AGENT_GATE_ALWAYS:-}
log_dir=${AGENT_LOG_DIR:-/var/log/homeserver-agents}

in_list() { local w; for w in $2; do [ "$w" = "$1" ] && return 0; done; return 1; }
gt() { awk -v a="$1" -v b="$2" 'BEGIN { exit !(a + 0 > b + 0) }'; }

red=() amber=()

# memory pressure (optional: missing file means meminfo-only)
psi=
if [ -r "$PROC_DIR/pressure/memory" ]; then
  psi=$(awk '$1 == "some" { for (i = 2; i <= NF; i++) if ($i ~ /^avg60=/) { sub("avg60=", "", $i); print $i } }' "$PROC_DIR/pressure/memory")
fi
if [ -n "$psi" ]; then
  if gt "$psi" "$GATE_PSI_RED"; then red+=("memory pressure ${psi}%")
  elif gt "$psi" "$GATE_PSI_AMBER"; then amber+=("memory pressure ${psi}%"); fi
fi

# swap and available memory
if [ -r "$PROC_DIR/meminfo" ]; then
  read -r avail_kb swap_total swap_free < <(awk '
    /^MemAvailable:/ { a = $2 } /^SwapTotal:/ { t = $2 } /^SwapFree:/ { f = $2 }
    END { print a + 0, t + 0, f + 0 }' "$PROC_DIR/meminfo")
  if [ "$swap_total" -gt 0 ]; then
    swap_pct=$(((swap_total - swap_free) * 100 / swap_total))
    avail_mb=$((avail_kb / 1024))
    if [ "$swap_pct" -gt "$GATE_SWAP_RED" ] && [ "$avail_mb" -lt "$GATE_AVAIL_RED_MB" ]; then
      red+=("swap ${swap_pct}% with ${avail_mb} MB available")
    elif [ "$swap_pct" -gt "$GATE_SWAP_AMBER" ]; then
      amber+=("swap ${swap_pct}%")
    fi
  fi
fi

# deploy in progress: the lock is held when a non-blocking flock fails
if [ -e "$DEPLOY_LOCK" ]; then
  if ! (exec 9<"$DEPLOY_LOCK" && flock -n 9) 2>/dev/null; then red+=("deploy in progress"); fi
fi

# running claude processes
n=$("$PGREP" -c -x claude 2>/dev/null || true)
n=${n:-0}
[[ "$n" =~ ^[0-9]+$ ]] || n=0
[ "$n" -lt "$GATE_CLAUDE_AMBER" ] || amber+=("$n claude processes running")

# optional token budget from the hub (fails open)
if [ -n "$AGENT_GATE_BUDGET_URL" ]; then
  body=$("$CURL" -s -f --max-time 2 "$AGENT_GATE_BUDGET_URL" 2>/dev/null || true)
  b_level=$(printf '%s' "$body" | sed -n 's/.*"verdict" *: *"\([a-z]*\)".*/\1/p')
  b_reason=$(printf '%s' "$body" | sed -n 's/.*"reason" *: *"\([^"]*\)".*/\1/p')
  b_reason=${b_reason:-token budget}
  case "$b_level" in
    red) red+=("$b_reason") ;;
    amber) amber+=("$b_reason") ;;
  esac
fi

join() { local IFS=,; echo "$*"; }

level=green reason="ok"
if [ ${#red[@]} -gt 0 ]; then
  level=red reason=$(join "${red[@]}")
  if in_list "$agent" "$AGENT_GATE_ALWAYS"; then
    echo "green (red ignored: $reason)"
    # an override is a run, not a skip; nothing logged
    exit 0
  fi
elif [ ${#amber[@]} -gt 0 ]; then
  level=amber reason=$(join "${amber[@]}")
  if in_list "$agent" "$AGENT_GATE_LIGHT"; then
    echo "green (amber: light job allowed)"
    exit 0
  fi
fi

if [ "$level" = green ]; then
  echo "green $reason"
  exit 0
fi

echo "$level $reason"
{ mkdir -p "$log_dir" && printf '%s skip %s %s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$agent" "$level" "$reason" >>"$log_dir/gate-skips.log"; } 2>/dev/null || true
exit 1
