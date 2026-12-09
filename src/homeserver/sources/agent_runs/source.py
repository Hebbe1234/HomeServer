import asyncio
from pathlib import Path
from zoneinfo import ZoneInfo

from homeserver.sources.agent_runs.parser import AgentRun, parse_run
from homeserver.sources.base import Record

RUN_KIND = "agent_run"


def run_external_id(run: AgentRun) -> str:
    return f"{run.agent}|{run.start.isoformat()}"


class AgentRunsSource:
    """When each scheduled agent ran, how long it took and how it ended, from its run logs.

    Reads the log directory (mounted read-only) and stores one record per run, keyed by agent and
    start, so a re-poll updates rather than duplicates: a run still going is stored without `end`
    and completed by a later poll. Log text is never stored. A missing directory means no agents
    run here: the source is idle, not failing.
    """

    name = "agent_runs"

    def __init__(
        self,
        directory: Path,
        interval_minutes: int,
        max_age_minutes: int,
        tz: ZoneInfo | None = None,
    ) -> None:
        self._dir = directory
        self.interval_minutes = interval_minutes
        self.max_age_minutes = max_age_minutes
        self._tz = tz

    def _scan(self) -> list[Record]:
        if not self._dir.is_dir():
            return []
        runs: dict[str, AgentRun] = {}
        for path in sorted(self._dir.iterdir()):
            if not path.is_file():
                continue
            try:
                with path.open(encoding="utf-8", errors="replace") as fh:
                    run = parse_run(path.name, fh, self._tz)
            except OSError:
                continue
            if run is not None:
                runs[run_external_id(run)] = run
        return [
            Record(
                self.name,
                RUN_KIND,
                key,
                {
                    "agent": r.agent,
                    "start": r.start.isoformat(),
                    "end": r.end.isoformat() if r.end else None,
                    "exit_code": r.exit_code,
                },
                r.start,
            )
            for key, r in runs.items()
        ]

    async def fetch(self) -> list[Record]:
        return await asyncio.to_thread(self._scan)
