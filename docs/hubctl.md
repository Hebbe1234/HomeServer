# hubctl (`hub`)

A small stdlib-only command line client for the HomeServer REST API (epic #804). Source:
`src/homeserver/hubctl.py`. It is installed as the `hub` command by the package
(`[project.scripts] hub = "homeserver.hubctl:entrypoint"`).

## Install

On a machine with the repo checked out:

```
uv tool install /path/to/HomeServer     # or: pip install --user /path/to/HomeServer
hub --help
```

## Config

`~/.config/hub/config.toml`, which must be mode 600 (the client refuses to read it otherwise):

```toml
url = "http://homeserver.lan:8000"
token = "..."
timeout = 10
```

`HUB_URL`, `HUB_TOKEN` and `HUB_TIMEOUT` override the file; `--config PATH` and `--timeout SECONDS`
override both. Without a url the default is `http://localhost:8000`.

## Commands

All commands except `status-line` and `completion` take `--json` to print the raw response.

| Command | What it shows |
| --- | --- |
| `hub today` | Today's date, weather, agenda and a tomorrow preview |
| `hub brief` | The text of today's brief |
| `hub next [--kind film\|book] [--minutes N] [--mood M]` | What to do next (film by default) |
| `hub tasks` | Open tasks with priority and due date |
| `hub health` | Server health, problems and the runway of expiring items |
| `hub runway` | Items that expire or need renewing, with days left |
| `hub status-line` | One short line for a status bar, see below |
| `hub completion bash\|zsh` | A shell completion script |
| `hub impacted [--base origin/master] [--map FILE]` | Test files and checks a git diff can touch, from the impact map (see below) |

Exit codes: 0 ok, 1 hub unreachable or timed out, 2 usage or config error, 3 hub rejected the
request (401, 403 or another HTTP error).

## Impact map (`hub impacted`)

`hub impacted` needs no hub or config. It reads the files changed since `<base>` (`git diff --name-only <base>...HEAD`) plus staged,
unstaged and untracked files (so it also works before you commit), looks the
changed `src/homeserver` files up in an impact map (`--map FILE` or `$HUB_IMPACT_MAP`; JSON
`{"files": {"src/homeserver/x.py": ["tests/test_x.py"]}}`, built as described in
`docs/impact-map.md`) and prints the test files, `ruff:`/`mypy:` paths and, for `web/**`, the web
checks. Anything it cannot vouch for (dependency files, migrations, SQL/Grafana assets, shared
test helpers, files missing from the map, no map at all) prints `unknown: run the full suite` and
exits 3 (here 3 means "run everything", not an HTTP error).

## Shell integration

Completion:

```
eval "$(hub completion bash)"     # in ~/.bashrc
eval "$(hub completion zsh)"      # in ~/.zshrc
```

`hub status-line` prints one line such as `next: 14:00 dentist | 4C`. The answer is cached for
60 seconds in `~/.cache/hub/status` (override with `HUB_STATUS_CACHE`). It waits at most 2 seconds,
on error it prints the stale cache or an empty line, and it always exits 0, so it is safe in a
prompt.

tmux:

```
set -g status-right '#(hub status-line)'
```

starship (`~/.config/starship.toml`):

```toml
[custom.hub]
command = "hub status-line"
when = "true"
format = "[$output]($style) "
```

bash PS1:

```
PS1='$(hub status-line) \w \$ '
```

## Login message (MOTD)

An opt-in installer, `deploy/install-hub-motd.sh`, installs `deploy/hub-motd.sh` as `/etc/update-motd.d/50-hub` (run it with sudo). At SSH login
it shows `hub health` and `hub brief --short` (each limited to 2 s, at most 12 lines, silent if
the hub is down). It changes nothing unless you run it; remove it with
`sudo deploy/install-hub-motd.sh --uninstall`. Both actions are idempotent.

## Security notes

- Mint a read-only token for the CLI: `docker compose exec app homeserver token create hub-cli --scope read`.
  Every command here only reads, so `read` is enough and a leaked token cannot change data.
- Keep the config file at mode 600; the client refuses wider permissions.
- Prefer `HUB_TOKEN` from a secret store over typing it on the command line.
- Over plain `http://` the token is visible on the network. Use the LAN or Tailscale, or an
  `https://` url (see the remote access section of the README).
