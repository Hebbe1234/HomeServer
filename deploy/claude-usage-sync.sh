#!/usr/bin/env bash
# Copy the Claude Code transcripts (*.jsonl only) to a directory only the hub container can read.
# The originals are mode 600 in a private home directory and the app runs as uid 10001, so
# HOMESERVER_CLAUDE_USAGE_DIR must point at this copy, not at ~/.claude/projects. The copy is owned by
# the app uid (CLAUDE_USAGE_OWNER, default 10001:10001) with mode 600/700: no other local user can read
# the prompt text in it. Chown needs root, so run as root (cron: sudo -n); needs rsync.
# Env: CLAUDE_USAGE_SRC (default ~/.claude/projects; set it explicitly when running under sudo),
# CLAUDE_USAGE_DEST (default /var/lib/claude-usage; create it once: sudo install -d -o 10001 -g 10001 -m 700 /var/lib/claude-usage).
# Cron, every 5 minutes: */5 * * * * sudo -n env CLAUDE_USAGE_SRC=$HOME/.claude/projects /opt/homeserver/deploy/claude-usage-sync.sh
set -euo pipefail

src="${CLAUDE_USAGE_SRC:-$HOME/.claude/projects}"
dest="${CLAUDE_USAGE_DEST:-/var/lib/claude-usage}"

# A missing source must not wipe the copy (--delete would otherwise empty it).
[ -d "$src" ] || { echo "claude usage source not found: $src" >&2; exit 1; }
[ -d "$dest" ] || { echo "claude usage destination not found: $dest" >&2; exit 1; }

exec rsync -a --delete --chown="${CLAUDE_USAGE_OWNER:-10001:10001}" --chmod=D700,F600 --include='*/' --include='*.jsonl' --exclude='*' "$src/" "$dest/"
