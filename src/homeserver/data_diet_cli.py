"""`homeserver data-diet dry-run`: what the downsampling policy would roll up. Never writes."""

import argparse
from datetime import timedelta

from sqlalchemy import func, select, text

from homeserver.core.clock import Clock, SystemClock
from homeserver.core.config import Settings, get_settings
from homeserver.sources.data_diet.policy import KEEP_FOREVER, estimate_savings
from homeserver.store.db import OpenRepo, make_engine, make_open_repo
from homeserver.store.models import DownsamplePolicyRow, RecordRow

HEADER = f"{'TARGET':<24}{'POLICY':<18}{'ROWS':>9}{'OLD':>9}{'DAILY':>8}{'SAVES':>12}  STATUS"
# Whole-row size of the old rows plus the number of distinct (kind, day) groups they collapse to.
OLD_SQL = text(
    """
    SELECT count(*) AS n,
           coalesce(sum(pg_column_size(r.*)), 0) AS bytes,
           count(DISTINCT (r.kind, (r.observed_at AT TIME ZONE 'UTC')::date)) AS groups
    FROM records r WHERE r.source = :source AND r.observed_at < :cutoff
    """
)


def _bytes(n: int) -> str:
    return f"{n / 1024:.1f} KiB" if n < 1024 * 1024 else f"{n / 1024 / 1024:.1f} MiB"


def dry_run(open_repo: OpenRepo, clock: Clock) -> list[str]:
    now = clock.now()
    lines = [HEADER]
    total = 0
    with open_repo() as repo:
        session = repo.session
        for p in session.scalars(select(DownsamplePolicyRow).order_by(DownsamplePolicyRow.target)):
            source = p.target.removeprefix("records:")
            rows = (
                session.scalar(
                    select(func.count()).select_from(RecordRow).where(RecordRow.source == source)
                )
                or 0
            )
            status = "approved" if p.approved else "needs approval"
            if p.rollup == KEEP_FOREVER or p.keep_days is None:
                lines.append(
                    f"{p.target:<24}{'keep forever':<18}{rows:>9}{'-':>9}{'-':>8}{'-':>12}  "
                    "never downsampled"
                )
                continue
            cutoff = now.replace(microsecond=0) - timedelta(days=p.keep_days)
            old = session.execute(OLD_SQL, {"source": source, "cutoff": cutoff}).one()
            saved = estimate_savings(int(old.n), int(old.groups), int(old.bytes))
            total += saved
            policy = f"{p.keep_days} d, {p.rollup}"
            lines.append(
                f"{p.target:<24}{policy:<18}{rows:>9}{int(old.n):>9}{int(old.groups):>8}"
                f"{_bytes(saved):>12}  {status}"
            )
    lines.append(f"estimated saving if every row above were approved: {_bytes(total)}")
    lines.append("dry run: nothing was changed and nothing is ever deleted by this command")
    return lines


def main(
    argv: list[str] | None = None,
    open_repo: OpenRepo | None = None,
    clock: Clock | None = None,
    settings: Settings | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="homeserver data-diet")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("dry-run", help="print what the policy would roll up; changes nothing")
    parser.parse_args(argv)
    opener = open_repo or make_open_repo(make_engine((settings or get_settings()).database_url))
    print("\n".join(dry_run(opener, clock or SystemClock())))
    return 0
