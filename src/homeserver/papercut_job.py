"""Weekly job: file an issue for each papercut cluster that recurred in three distinct weeks.

Filed with the `papercut` label (never `auto-breakdown`, a human decides what to do with it).
The filed cluster is stored right after the issue is created, so a re-run never duplicates it.
Log lines never include the token or GitHub response bodies.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta
from zoneinfo import ZoneInfo

from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.papercut_clusters import CUT_WINDOW_DAYS, Cluster, due_clusters, to_cut
from homeserver.sources.github.admin import GithubAdminClient, GithubAdminError
from homeserver.store.db import OpenRepo
from homeserver.store.repo import Papercut, Repository

logger = logging.getLogger(__name__)

PAPERCUT_LABEL = "papercut"


def _context(p: Papercut, tz: ZoneInfo) -> str:
    where = "/".join(x for x in (p.screen, p.card) if x) or "no screen recorded"
    bits = [f"{p.created_at.astimezone(tz):%Y-%m-%d}", where]
    if p.device_kind:
        bits.append(p.device_kind)
    if p.build_version:
        bits.append(f"build {p.build_version}")
    line = "- " + ", ".join(bits)
    if p.text:
        line += f": {p.text}"
    recent = ", ".join(f"{e.get('card')} {e.get('kind')}" for e in p.events[-5:])
    return line + (f" (before: {recent})" if recent else "")


def issue_body(cluster: Cluster, papercuts: dict[int, Papercut], tz: ZoneInfo) -> str:
    lines = [
        f"Papercuts at `{cluster.key}` came up in {cluster.weeks} different weeks "
        f"within the last {CUT_WINDOW_DAYS} days.",
        "",
        "**Captured contexts**",
        *(_context(papercuts[c.id], tz) for c in cluster.cuts),
        "",
        "Filed automatically by the weekly papercut job.",
    ]
    return "\n".join(lines)


async def file_due_clusters(
    repo: Repository, client: GithubAdminClient, clock: Clock, tz: ZoneInfo
) -> int:
    """File every due, not yet filed cluster; return how many issues were created."""
    now = clock.now()
    papercuts = {p.id: p for p in repo.papercuts_since(now - timedelta(days=CUT_WINDOW_DAYS))}
    clusters = due_clusters(
        [to_cut(p) for p in papercuts.values()], now, tz, repo.filed_papercut_clusters()
    )
    filed = 0
    for cluster in clusters:
        title = f"Papercut: {cluster.key} keeps annoying"
        try:
            issue = await client.create_issue(
                title, issue_body(cluster, papercuts, tz), [PAPERCUT_LABEL]
            )
        except GithubAdminError as exc:
            logger.warning("papercut cluster %s not filed, github failed: %s", cluster.key, exc)
            continue
        repo.add_filed_papercut_cluster(cluster.key, issue.number, now)
        repo.session.commit()
        filed += 1
    return filed


def make_papercut_job(
    settings: Settings, open_repo: OpenRepo, clock: Clock
) -> Callable[[], Awaitable[None]]:
    async def job() -> None:
        if settings.github_token is None:
            return
        try:
            async with GithubAdminClient(
                settings.github_token.get_secret_value(), settings.github_repo
            ) as client:
                with open_repo() as repo:
                    await file_due_clusters(repo, client, clock, ZoneInfo(settings.timezone))
        except Exception:
            logger.error("papercut clustering failed")

    return job
