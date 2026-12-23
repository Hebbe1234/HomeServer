import asyncio
from pathlib import Path
from zoneinfo import ZoneInfo

from homeserver.sources.agent_runs.parser import (
    SKIP_LOG_NAME,
    AgentRun,
    AgentSkip,
    parse_run,
    parse_skip_line,
)
from homeserver.sources.base import Record

RUN_KIND = "agent_run"
SKIP_KIND = "agent_skip"


def run_external_id(run: AgentRun) -> str:
    return f"{run.agent}|{run.start.isoformat()}"


class AgentRunsSource:
    """When each scheduled agent ran, how long it took and how it ended, from its run logs.

    Reads the log directory (mounted read-only) and stores one record per run, keyed by agent and
    start, so a re-poll updates rather than duplicates: a run still going is stored without `end`
    and completed by a later poll. `gate-skips.log` in the same directory becomes one `agent_skip`
    record per skipped tick (agent, time, level and a reason class, never the reason text), keyed
    by agent and time; a missing file or a malformed line is ignored. Log text is never stored.
    A missing directory means no agents run here: the source is idle, not failing.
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
            if not path.is_file() or path.name == SKIP_LOG_NAME:
                continue
            try:
                with path.open(encoding="utf-8", errors="replace") as fh:
                    run = parse_run(path.name, fh, self._tz)
            except OSError:
                continue
            if run is not None:
                runs[run_external_id(run)] = run
        records = [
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
        return records + self._skips()

    def _skips(self) -> list[Record]:
        seen: dict[str, AgentSkip] = {}
        try:
            with (self._dir / SKIP_LOG_NAME).open(encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    skip = parse_skip_line(line)
                    if skip is not None:
                        seen[f"{skip.agent}|{skip.at.isoformat()}"] = skip
        except OSError:
            return []
        return [
            Record(
                self.name,
                SKIP_KIND,
                key,
                {
                    "agent": k.agent,
                    "at": k.at.isoformat(),
                    "level": k.level,
                    "reason_class": k.reason_class,
                },
                k.at,
            )
            for key, k in seen.items()
        ]

    async def fetch(self) -> list[Record]:
        return await asyncio.to_thread(self._scan)
