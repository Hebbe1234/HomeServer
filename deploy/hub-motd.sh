#!/usr/bin/env bash
# SSH login banner fragment (installed to /etc/update-motd.d/50-hub by install-hub-motd.sh).
# Prints the hub's server health and today's brief. Silent on any failure and bounded in time,
# so an SSH login is never blocked or cluttered. Output is at most 12 lines.
#
# pam_motd runs this as root with PAM_USER set to the person logging in. The hub client and its
# config.toml live in that user's home, so run hub as them (runuser) with their ~/.local/bin on PATH.
as_user=()
if [ "$(id -u)" = 0 ] && [ -n "${PAM_USER:-}" ] && [ "$PAM_USER" != root ]; then
  home=$(getent passwd "$PAM_USER" | cut -d: -f6)
  [ -n "$home" ] || exit 0
  PATH="$home/.local/bin:$PATH"
  as_user=(runuser -u "$PAM_USER" -- env "HOME=$home" "PATH=$PATH")
fi
command -v hub >/dev/null 2>&1 || exit 0

health=$(timeout 2 "${as_user[@]}" hub health 2>/dev/null) || exit 0
brief=$(timeout 2 "${as_user[@]}" hub brief --short 2>/dev/null) || brief=""
[ -n "$health" ] || exit 0

{
  printf '%s\n' "$health"
  [ -z "$brief" ] || printf 'Brief: %s\n' "$brief"
} | head -n 12
exit 0
