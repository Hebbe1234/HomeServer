#!/usr/bin/env bash
# Homework desk agent (#1650): research the Todoist tasks labelled `lektie` and post a Danish comment.
# Usage: homework-desk.sh [--dry-run]
#   --dry-run  fetch GET /homework and print the queue plus a "would post" line per task; no claude, no write.
# Order: flock, agent-gate (red/skipped amber exits 1 without anything else, budget red included via
# AGENT_GATE_BUDGET_URL), fetch the queue, run headless claude with the prompt file and the queue.
# claude only gets WebSearch and WebFetch (no shell); it prints answer blocks and this script does the
# one write, POST /homework/{id}/answer, for ids that were in the queue.
# Env: HOMEWORK_URL (default http://127.0.0.1:8000/homework), HOMEWORK_AUTH (full header line, default read
# from ~/.claude.json like the ideas agent), HOMEWORK_MAX_TASKS (3), HOMEWORK_TIMEOUT (20m).
# Test overrides: GATE, CLAUDE, CURL, AGENT_LOG_DIR, PROMPT_FILE.
set -uo pipefail

dry_run=0
case "${1:-}" in
  "") ;;
  --dry-run) dry_run=1 ;;
  *) echo "usage: homework-desk.sh [--dry-run]" >&2; exit 2 ;;
esac

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
[ -r "$HOME/.config/claude/token.env" ] && . "$HOME/.config/claude/token.env"
GATE=${GATE:-$SCRIPT_DIR/agent-gate.sh}
CLAUDE=${CLAUDE:-claude}
CURL=${CURL:-curl}
PROMPT_FILE=${PROMPT_FILE:-$SCRIPT_DIR/homework-desk.prompt.md}
HOMEWORK_URL=${HOMEWORK_URL:-http://127.0.0.1:8000/homework}
HOMEWORK_MAX_TASKS=${HOMEWORK_MAX_TASKS:-3}
HOMEWORK_TIMEOUT=${HOMEWORK_TIMEOUT:-20m}
LOGDIR=${AGENT_LOG_DIR:-/var/log/homeserver-agents}
export AGENT_LOG_DIR=$LOGDIR HOMEWORK_URL

mkdir -p "$LOGDIR" 2>/dev/null || true
exec 8>"$LOGDIR/.homework-lock"
flock -n 8 || { echo "homework-desk already running"; exit 0; }

if ! verdict=$("$GATE" homework-desk); then
  echo "gate: $verdict"
  exit 1
fi
echo "gate: $verdict"

if [ -z "${HOMEWORK_AUTH:-}" ]; then
  tok=$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["projects"]["/home/claude-srv"]["mcpServers"]["homeserver"]["headers"]["Authorization"])' "$HOME/.claude.json" 2>/dev/null || true)
  [ -z "$tok" ] || HOMEWORK_AUTH="Authorization: $tok"
fi
export HOMEWORK_AUTH=${HOMEWORK_AUTH:-X-No-Auth: none}

if ! queue=$("$CURL" -fsS --max-time 20 -H "$HOMEWORK_AUTH" "$HOMEWORK_URL"); then
  echo "could not fetch $HOMEWORK_URL" >&2
  exit 1
fi

# one "id<TAB>title" line per task, capped
lines=$(printf '%s' "$queue" | python3 -I -c '
import json, sys
cap = int(sys.argv[1])
d = json.load(sys.stdin)
for t in d.get("queue", [])[:cap]:
    print(t["id"] + "\t" + " ".join(t["content"].split()))
' "$HOMEWORK_MAX_TASKS") || { echo "unreadable queue" >&2; exit 1; }
capped=$(printf '%s' "$queue" | python3 -I -c '
import json, sys
d = json.load(sys.stdin)
d["queue"] = d.get("queue", [])[: int(sys.argv[1])]
print(json.dumps(d, ensure_ascii=False))
' "$HOMEWORK_MAX_TASKS")
skipped=$(printf '%s' "$queue" | python3 -I -c 'import json,sys;print(len(json.load(sys.stdin).get("skipped", [])))' 2>/dev/null || echo 0)

n=0
[ -z "$lines" ] || n=$(printf '%s\n' "$lines" | wc -l)
echo "queue: $n task(s), $skipped skipped"
if [ "$n" -eq 0 ]; then exit 0; fi

if [ "$dry_run" -eq 1 ]; then
  while IFS=$'\t' read -r id title; do
    echo "would post: $id $title"
  done <<<"$lines"
  exit 0
fi

# Post each "=== ANSWER <id> ===" block of claude's output, only for ids that were in the queue.
post_answers() {
  local work id
  work=$(mktemp -d)
  printf '%s' "$lines" | cut -f1 >"$work/ids"
  python3 -I -c '
import json, re, sys
ids = set(open(sys.argv[1]).read().split())
text = open(sys.argv[2], encoding="utf-8", errors="replace").read()
done = set()
for m in re.finditer(r"^=== ANSWER (\S+) ===\n(.*?)\n=== END ===", text, re.S | re.M):
    task, body = m.group(1), m.group(2).strip()
    if task in ids and task not in done and body:
        done.add(task)
        with open(f"{sys.argv[3]}/{task}.json", "w", encoding="utf-8") as f:
            json.dump({"text": body[:3000]}, f, ensure_ascii=False)
' "$work/ids" "$ANSWERS" "$work"
  for f in "$work"/*.json; do
    [ -e "$f" ] || continue
    id=$(basename "$f" .json)
    if "$CURL" -fsS -X POST -H "$HOMEWORK_AUTH" -H 'Content-Type: application/json' \
      "$HOMEWORK_URL/$id/answer" -d @"$f" >/dev/null; then
      echo "posted answer for $id"
    else
      echo "answer for $id not posted (already answered or failed)"
    fi
  done
  rm -rf "$work"
}

find "$LOGDIR" -name "homework-*.log" -mtime +14 -delete 2>/dev/null || true
RUN_LOG="$LOGDIR/homework-$(date +%Y%m%d-%H%M%S).log"
prompt="$(cat "$PROMPT_FILE")

## Queue (GET /homework, already capped)
$capped
"
ANSWERS="$RUN_LOG.out"
{
  echo "== $(date -Is) start"
  # No shell tool: claude only researches and prints answer blocks; this wrapper does the one write.
  timeout "$HOMEWORK_TIMEOUT" "$CLAUDE" -p "$prompt" --model claude-sonnet-5-5 \
    --allowedTools "WebSearch" "WebFetch" | tee "$ANSWERS"
  rc=${PIPESTATUS[0]}
  post_answers
  echo "== $(date -Is) exit $rc"
  echo "$rc" >"$RUN_LOG.rc"
} >>"$RUN_LOG.tmp" 2>&1
rm -f "$ANSWERS"
rc=$(cat "$RUN_LOG.rc" 2>/dev/null || echo 1)
rm -f "$RUN_LOG.rc"
mv "$RUN_LOG.tmp" "$RUN_LOG" # one Loki block per run
exit "$rc"
