"""Scheduled welfare check: collect, evaluate, persist, then notify (see docs/welfare.md).

The new state is committed before the command runs, so an alert fires once per episode even if
the hub restarts or the command fails. The notifier never raises.
"""

import asyncio
import logging
import os
import subprocess
from collections.abc import Awaitable, Callable
from datetime import datetime

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.queries import away_windows
from homeserver.store.db import OpenRepo
from homeserver.store.repo import Repository
from homeserver.welfare import Action, WelfareState, evaluate, last_signs_of_life

logger = logging.getLogger(__name__)

MESSAGES: dict[str, str] = {
    "nudge": "HomeServer welfare: no sign of life seen for a while. Open the Day screen and tap "
    "'I'm fine'.",
    "alert": "HomeServer welfare ALERT: still no sign of life after the nudge. Please check on "
    "the owner.",
}

Runner = Callable[..., "subprocess.CompletedProcess[str]"]


def notify(settings: Settings, action: Action, run: Runner = subprocess.run) -> bool:
    """Send one message; True when the command was run and exited 0. Never raises."""
    message = MESSAGES[action]
    if settings.welfare_dry_run or not settings.welfare_notify_cmd.strip():
        logger.warning("welfare dry run, would send %s: %s", action, message)
        return False
    try:
        result = run(
            ["bash", "-c", settings.welfare_notify_cmd],
            env={**os.environ, "WELFARE_MESSAGE": message},
            timeout=30,
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception:
        logger.exception("welfare notify command could not run")
        return False
    if result.returncode != 0:
        logger.error("welfare notify command failed (exit %s)", result.returncode)
        return False
    return True


def check(
    repo: Repository, settings: Settings, clock: Clock, run: Runner = subprocess.run
) -> tuple[Action, ...]:
    """One check: evaluate, persist the new state, then carry out the actions."""
    now = clock.now()
    row = repo.get_welfare_state()
    state = WelfareState(
        row.level if row else "ok",  # type: ignore[arg-type]
        row.nudged_at if row else None,
        row.alerted_at if row else None,
    )
    snooze = row.snooze_until if row else None
    outcome = evaluate(
        last_signs_of_life(repo, settings, now),
        state,
        now,
        settings,
        away_windows(repo, settings, clock),
        snooze,
    )
    new = outcome.state
    since: datetime = row.since if row and row.level == new.level else now
    repo.save_welfare_state(new.level, since, new.nudged_at, new.alerted_at, snooze)
    repo.session.commit()
    for action in outcome.actions:
        notify(settings, action, run)
    return outcome.actions


def make_welfare_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    def run_once() -> None:
        with open_repo() as repo:
            check(repo, settings, clock)

    async def job() -> None:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("welfare check failed")

    return job
