#!/usr/bin/env bash
# SSH login banner fragment (installed to /etc/update-motd.d/50-hub by install-hub-motd.sh).
# Prints the hub's server health and today's brief. Silent on any failure and bounded in time,
# so an SSH login is never blocked or cluttered. Output is at most 12 lines.
command -v hub >/dev/null 2>&1 || exit 0

health=$(timeout 2 hub health 2>/dev/null) || exit 0
brief=$(timeout 2 hub brief --short 2>/dev/null) || brief=""
[ -n "$health" ] || exit 0

{
  printf '%s\n' "$health"
  [ -z "$brief" ] || printf 'Brief: %s\n' "$brief"
} | head -n 12
exit 0
