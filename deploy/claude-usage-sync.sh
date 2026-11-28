#!/usr/bin/env bash
# Copy the Claude Code transcripts (*.jsonl only) to a directory the hub container can read.
# The originals are mode 600 in a private home directory and the app runs as uid 10001, so
# HOMESERVER_CLAUDE_USAGE_DIR must point at this copy, not at ~/.claude/projects.
# Env: CLAUDE_USAGE_SRC (default ~/.claude/projects), CLAUDE_USAGE_DEST (default /var/lib/claude-usage;
# create it once: sudo install -d -o "$USER" -m 755 /var/lib/claude-usage).
# Cron, every 5 minutes: */5 * * * * /opt/homeserver/deploy/claude-usage-sync.sh
# The copy is world-readable and holds prompt text; the hub only stores counts. Needs rsync.
set -euo pipefail

src="${CLAUDE_USAGE_SRC:-$HOME/.claude/projects}"
dest="${CLAUDE_USAGE_DEST:-/var/lib/claude-usage}"

# A missing source must not wipe the copy (--delete would otherwise empty it).
[ -d "$src" ] || { echo "claude usage source not found: $src" >&2; exit 1; }
[ -d "$dest" ] || { echo "claude usage destination not found: $dest" >&2; exit 1; }

exec rsync -a --delete --chmod=D755,F644 --include='*/' --include='*.jsonl' --exclude='*' "$src/" "$dest/"
