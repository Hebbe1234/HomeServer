"""`python -m homeserver.vault backfill --days 730`: one-off fill of the vault from history."""

import argparse
import logging
import sys
from collections.abc import Sequence
from zoneinfo import ZoneInfo

from homeserver.core.clock import SystemClock
from homeserver.core.config import get_settings
from homeserver.store.db import make_engine, make_open_repo
from homeserver.vault.writer import STOP_DISK_LOW, backfill_days, run_days


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m homeserver.vault")
    sub = parser.add_subparsers(dest="command", required=True)
    bf = sub.add_parser("backfill", help="write the past N complete days; safe to re-run")
    bf.add_argument("--days", type=int, default=730)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    if not settings.vault_dir:
        print("HOMESERVER_VAULT_DIR is not set", file=sys.stderr)
        return 2
    if args.days < 1:
        print("--days must be at least 1", file=sys.stderr)
        return 2
    clock = SystemClock()
    today = clock.now().astimezone(ZoneInfo(settings.timezone)).date()
    open_repo = make_open_repo(make_engine(settings.database_url))
    # Resumable: days that already have a file are skipped, so a re-run continues where it stopped.
    result = run_days(
        settings, open_repo, clock, backfill_days(today, args.days), skip_existing=True
    )
    print(
        f"written {len(result.written)}, already there {result.existing}, "
        f"no content {result.empty}, unchanged {result.unchanged}"
    )
    if result.stopped == STOP_DISK_LOW:
        print("stopped: free disk space is below the floor; free some and re-run", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
