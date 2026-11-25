#!/usr/bin/env bash
# Set secrets in the server's .env without ever showing them: prompted with no echo, never passed as
# an argument (so not in shell history or `ps`), never printed. Run it on the server:
#   sudo bash /opt/homeserver/deploy/set-secret.sh [--no-apply] KEY [KEY...]
#   sudo bash /opt/homeserver/deploy/set-secret.sh --list     # names only, never values
#   sudo bash /opt/homeserver/deploy/set-secret.sh [--no-apply] --unset KEY [KEY...]   # remove keys
# An existing assignment of KEY is replaced (no duplicates); other lines, comments and the file's
# owner and mode are kept. --apply then runs `docker compose up -d` so the app picks the change up
# (compose reads .env only when the stack is brought up).
# Env: DEPLOY_DIR (default /opt/homeserver). Values come from the terminal (asked twice) or, when
# stdin is not a terminal, one line per KEY from stdin (for automation).
set -euo pipefail
umask 077

DEPLOY_DIR=${DEPLOY_DIR:-/opt/homeserver}
ENV_FILE="$DEPLOY_DIR/.env"

usage() {
  echo "usage: set-secret.sh [--no-apply] KEY [KEY...] | [--no-apply] --unset KEY [KEY...] | --list" >&2
  exit 2
}

apply=1 list=0 unset=0 keys=()
for arg in "$@"; do
  case "$arg" in
    --apply) apply=1 ;;
    --no-apply) apply=0 ;;
    --list) list=1 ;;
    --unset) unset=1 ;;
    -*) usage ;;
    *) keys+=("$arg") ;;
  esac
done

[ -f "$ENV_FILE" ] || { echo "missing $ENV_FILE; run deploy/bootstrap.sh first" >&2; exit 1; }
[ -r "$ENV_FILE" ] && [ -w "$ENV_FILE" ] || { echo "cannot read and write $ENV_FILE; run with sudo" >&2; exit 1; }

if [ "$list" -eq 1 ]; then
  [ "${#keys[@]}" -eq 0 ] || usage
  re='^[[:space:]]*(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_]*)[[:space:]]*=(.*)$'
  while IFS= read -r line || [ -n "$line" ]; do
    if [[ $line =~ $re ]]; then
      if [ -n "${BASH_REMATCH[3]//[[:space:]]/}" ]; then
        echo "${BASH_REMATCH[2]}: set"
      else
        echo "${BASH_REMATCH[2]}: empty"
      fi
    fi
  done <"$ENV_FILE"
  exit 0
fi

[ "${#keys[@]}" -gt 0 ] || usage
for k in "${keys[@]}"; do
  [[ $k =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || { echo "invalid variable name: $k" >&2; exit 2; }
done

# Ask for every value first, so a bad one changes nothing. (--unset asks for nothing.)
declare -A rendered=()
for k in "${keys[@]}"; do
  [ "$unset" -eq 0 ] || break
  if [ -t 0 ]; then
    IFS= read -rsp "Value for $k (hidden): " v && echo >&2
    IFS= read -rsp "Again to confirm: " v2 && echo >&2
    [ "$v" = "$v2" ] || { echo "the two entries differ; nothing changed" >&2; exit 1; }
  else
    IFS= read -r v || v=""
  fi
  v=${v%$'\r'}
  [ -n "$v" ] || { echo "empty value for $k; nothing changed" >&2; exit 1; }
  if [[ $v =~ ^[A-Za-z0-9_@%+=:,./-]+$ ]]; then
    rendered[$k]=$v
  elif [[ $v != *"'"* ]]; then
    rendered[$k]="'$v'" # single quotes: compose keeps spaces and # literally and does no $ expansion
  else
    echo "value for $k contains a single quote, which .env cannot hold safely; nothing changed" >&2
    exit 1
  fi
done

# Rewrite without the old assignments of these keys, append the new ones, then replace the file in
# one step. Pure bash: the values are never an argument of any other program.
declare -A found=()
tmp=$(mktemp "$DEPLOY_DIR/.env.XXXXXX")
trap 'rm -f "$tmp"' EXIT
while IFS= read -r line || [ -n "$line" ]; do
  drop=0
  for k in "${keys[@]}"; do
    re="^[[:space:]]*(export[[:space:]]+)?${k}[[:space:]]*="
    if [[ $line =~ $re ]]; then
      drop=1
      found[$k]=1
      break
    fi
  done
  [ "$drop" -eq 1 ] || printf '%s\n' "$line" >>"$tmp"
done <"$ENV_FILE"
if [ "$unset" -eq 0 ]; then
  for k in "${keys[@]}"; do
    printf '%s=%s\n' "$k" "${rendered[$k]}" >>"$tmp"
  done
fi
chmod --reference="$ENV_FILE" "$tmp"
chown --reference="$ENV_FILE" "$tmp" 2>/dev/null || true # only root can; the same owner anyway when not
mv -f "$tmp" "$ENV_FILE"
trap - EXIT

for k in "${keys[@]}"; do
  if [ "$unset" -eq 1 ]; then
    if [ -n "${found[$k]:-}" ]; then echo "removed $k"; else echo "not present: $k"; fi
  else
    echo "set $k (value hidden)"
  fi
done

if [ "$apply" -eq 1 ]; then
  owner=$(stat -c %U "$ENV_FILE")
  cd "$DEPLOY_DIR"
  if [ "$(id -u)" -eq 0 ] && [ "$owner" != root ]; then
    sudo -u "$owner" docker compose up -d
  else
    docker compose up -d
  fi
else
  echo "not applied (--no-apply): run  cd $DEPLOY_DIR && docker compose up -d  to use the new values"
fi
