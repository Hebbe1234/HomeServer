# Deploy to the home server: design

Status: approved by the owner in conversation, 2026-11-22. Closes issue #10.

## Intent and why

Every merge to `master` that passes CI should end up running on the home
server without manual steps, and the history in Postgres must survive.

## Goals

- Automatic deploy of the exact commit that passed CI on `master`.
- Health-checked deploy with automatic rollback to the previous commit.
- One-time, scripted server bootstrap the owner runs by hand.
- Daily database backup with 14-day retention.
- Secrets stay on the server (`/opt/homeserver/.env`), never in GitHub.

## Non-goals

- Deploying from PRs or forks; multi-server or zero-downtime deploys.
- Registry/image publishing (rejected approach B), Tailscale/SSH deploys (C).
- Installing Docker itself (the bootstrap checks for it and stops with a message).
- Monitoring/alerting beyond the failed workflow run.

## Anti-goals

- Repo code running on the server for any event other than a successful
  `master` CI run.
- A failed deploy leaving the service down with no rollback.
- Any secret value in the repo or in workflow logs.

## Approaches

- **A. Self-hosted runner on the server (chosen).** Outbound-only connection
  to GitHub, no inbound ports; the deploy job runs `docker compose` locally.
- B. Registry plus pull-based updater: no repo code on server, but lagging
  deploys and weaker rollback.
- C. Tailscale from a hosted runner: extra network software and stored
  credentials.

## Design

- `deploy/bootstrap.sh` (run once on the server, Debian/Ubuntu assumed,
  Docker + compose plugin required): creates a non-root `homeserver-runner`
  user in the `docker` group; clones the repo to `/opt/homeserver`; creates
  `.env` from `.env.example` and tells the owner which values to fill in;
  downloads, configures (label `homeserver`) and installs the GitHub Actions
  runner as a systemd service using a registration token the owner pastes at
  a prompt; installs the backup script and systemd timer.
- `.github/workflows/deploy.yml`: triggered by `workflow_run` of the `CI`
  workflow, `types: [completed]`, running only when the conclusion is
  `success`, the branch is `master`, and the event is a `push`. Job runs on
  `[self-hosted, homeserver]` with `concurrency: deploy` (queued, not
  cancelled). Steps: record the currently deployed commit; fetch and check
  out the CI-tested `head_sha` in `/opt/homeserver`; `docker compose up -d
  --build --wait`; verify `/health` reports `"db":"up"`; on failure check out
  the previous commit, `docker compose up -d --build --wait` again, and fail
  the run. `.env` and the Postgres volume are never touched by the deploy.
- `deploy/deploy.sh`: the deploy/rollback logic itself, called by the
  workflow, so it can be run by hand and tested with a stubbed `docker` and
  `curl` (bats-free: plain bash tests under `tests/deploy/`, run in CI).
- `deploy/backup.sh` + `deploy/homeserver-backup.{service,timer}`: daily
  `docker compose exec -T db pg_dump` into `/opt/homeserver-backups`, gzip,
  keep 14 files.
- README: deploy, rollback, restore-from-backup and runner-maintenance
  sections.

## Constraints

- The runner executes only `master` workflows (private repo; deploy workflow
  gated as above). Never use `pull_request` triggers on the self-hosted
  runner.
- Scripts are POSIX-ish bash with `set -euo pipefail`, shellcheck-clean in CI.

## Left to the builder

Exact runner version pinning and download/verification, health-check retry
timings, backup file naming, test stub mechanics.
