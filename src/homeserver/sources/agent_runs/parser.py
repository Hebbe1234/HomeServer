import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

# Log file prefix -> agent name ("run" is the autopilot's own log).
PREFIXES = {
    "run": "autopilot",
    "breakdown": "breakdown",
    "janitor": "janitor",
    "merger": "merger",
    "ideas": "ideas",
}
# A run is written to "<name>.log.tmp" and renamed when it ends, so a running one has that suffix.
_NAME = re.compile(r"^(run|breakdown|janitor|merger|ideas)-(\d{8})-(\d{6})\.log(?:\.tmp)?$")
_START = re.compile(r"^== (\S+) start\s*$")
_EXIT = re.compile(r"^== (\S+) exit (\d+)\s*$")


@dataclass(frozen=True)
class AgentRun:
    """One agent run. Only the timing and outcome are kept, never the log text."""

    agent: str
    start: datetime
    end: datetime | None = None
    exit_code: int | None = None


def parse_log_name(name: str, tz: ZoneInfo | None = None) -> tuple[str, datetime] | None:
    """(agent, start from the file name) or None when the name is not an agent log."""
    m = _NAME.match(name)
    if m is None:
        return None
    try:
        naive = datetime.strptime(m.group(2) + m.group(3), "%Y%m%d%H%M%S")
    except ValueError:
        return None
    return PREFIXES[m.group(1)], naive.replace(tzinfo=tz or UTC)


def _iso(text: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def parse_run(name: str, lines: Iterable[str], tz: ZoneInfo | None = None) -> AgentRun | None:
    """The run in one log file, or None for a foreign file name.

    The start comes from the `== <iso> start` line (the file name's stamp when it is missing); the
    end and exit code from the last `== <iso> exit <code>` line, absent while the run is going.
    """
    named = parse_log_name(name, tz)
    if named is None:
        return None
    agent, start = named
    end: datetime | None = None
    code: int | None = None
    seen_start = False
    for line in lines:
        if line[:3] != "== ":
            continue
        s = _START.match(line)
        if s and not seen_start:
            at = _iso(s.group(1))
            if at is not None:
                start, seen_start = at, True
            continue
        e = _EXIT.match(line)
        if e:
            at = _iso(e.group(1))
            if at is not None:
                end, code = at, int(e.group(2))
    return AgentRun(agent, start.astimezone(UTC), end and end.astimezone(UTC), code)


# gate-skips.log lines (deploy/agent-gate.sh): "<ISO time> skip <agent> <level> <reason>"
SKIP_LOG_NAME = "gate-skips.log"
SKIP_CLASSES = ("memory", "swap", "deploy", "running", "budget")
_SKIP = re.compile(r"^(\S+) skip ([a-z][a-z0-9_-]{0,30}) (amber|red) (.+?)\s*$")
# First matching phrase wins; the reason text is reduced to the class, numbers are dropped.
_REASON_CLASSES = (
    ("deploy", "deploy"),
    ("budget", "budget"),
    ("memory pressure", "memory"),
    ("swap", "swap"),
    ("claude process", "running"),
)


@dataclass(frozen=True)
class AgentSkip:
    """One tick an agent skipped because the traffic light was not green. No reason text."""

    agent: str
    at: datetime
    level: str
    reason_class: str


def reason_class(reason: str) -> str | None:
    """memory|swap|deploy|running|budget from the first recognisable reason, else None."""
    for part in reason.split(","):
        low = part.lower()
        for needle, cls in _REASON_CLASSES:
            if needle in low:
                return cls
    return None


def parse_skip_line(line: str) -> AgentSkip | None:
    m = _SKIP.match(line)
    if m is None:
        return None
    at = _iso(m.group(1))
    cls = reason_class(m.group(4))
    if at is None or cls is None:
        return None
    return AgentSkip(m.group(2), at.astimezone(UTC), m.group(3), cls)
