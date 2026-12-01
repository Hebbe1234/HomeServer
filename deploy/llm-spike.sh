#!/usr/bin/env bash
# Night scribe spike (#777): send N archived .txt files to Ollama and print seconds per article.
# Usage: deploy/llm-spike.sh [-n N] [-m MODEL] [-d ARCHIVE_DIR] [-u BASE_URL]
# Defaults: N=10, model qwen2.5:3b, dir /opt/homeserver-archive, url http://127.0.0.1:11434.
# Needs curl and python3 on the host. Read-only: it never writes to the archive.
set -euo pipefail

N=10
MODEL="${HOMESERVER_LLM_MODEL:-qwen2.5:3b}"
DIR="${HOMESERVER_ARCHIVE_DIR:-/opt/homeserver-archive}"
URL="http://127.0.0.1:${LLM_PORT:-11434}"
while getopts "n:m:d:u:" opt; do
  case "$opt" in
    n) N="$OPTARG" ;;
    m) MODEL="$OPTARG" ;;
    d) DIR="$OPTARG" ;;
    u) URL="$OPTARG" ;;
    *) echo "usage: $0 [-n N] [-m MODEL] [-d ARCHIVE_DIR] [-u BASE_URL]" >&2; exit 2 ;;
  esac
done

[[ "$N" =~ ^[0-9]+$ ]] && (( N > 0 )) || { echo "N must be a positive integer" >&2; exit 2; }
[[ -d "$DIR" ]] || { echo "archive dir not found: $DIR" >&2; exit 1; }

mapfile -t FILES < <(find "$DIR" -maxdepth 1 -name '*.txt' -size +1k | sort | head -n "$N")
(( ${#FILES[@]} > 0 )) || { echo "no .txt files in $DIR" >&2; exit 1; }

total=0
count=0
printf '%-24s %8s %8s\n' file chars seconds
for f in "${FILES[@]}"; do
  payload=$(python3 -I - "$f" "$MODEL" <<'PY'
import json, sys
text = open(sys.argv[1], encoding="utf-8", errors="replace").read()[:8000]
prompt = ("Write a gist of this article in one or two sentences, in the same language as the article.\n\n" + text)
print(json.dumps({"model": sys.argv[2], "prompt": prompt, "stream": False}))
PY
)
  start=$(date +%s.%N)
  curl -fsS --max-time 600 "$URL/api/generate" -d "$payload" >/dev/null
  secs=$(awk -v a="$start" -v b="$(date +%s.%N)" 'BEGIN{printf "%.1f", b-a}')
  printf '%-24s %8s %8s\n' "$(basename "$f")" "$(wc -c <"$f")" "$secs"
  total=$(awk -v t="$total" -v s="$secs" 'BEGIN{print t+s}')
  count=$((count+1))
done
awk -v t="$total" -v c="$count" 'BEGIN{printf "articles: %d  total: %.1fs  mean: %.1fs/article\n", c, t, t/c}'
echo "Peak RAM: run 'docker stats --no-stream' in another terminal while this runs."
