"""Extract the owner's own typed prompts from Claude Code transcripts (Retyped, #1080).

Only genuine typed user messages are yielded. Tool results, system reminders and
slash-command wrappers, interrupt markers, sidechain (sub-agent) and meta messages, and long or
code-fenced pasted blocks are skipped. Nothing is stored here; callers keep only
fingerprints, counts and short quotes.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from homeserver.sources.claude_usage.parser import _parse_ts

MAX_PROMPT_CHARS = 600
# Claude Code writes this as a user message when the owner interrupts it; nobody typed it.
INTERRUPT_PREFIX = "[Request interrupted by user"

_WORD = re.compile(r"[^\W_]+", re.UNICODE)

STOP_WORDS: frozenset[str] = frozenset(
    """
    a an the and or but if then so of to in on at by for with from as is are was were be been
    being am do does did done have has had it its this that these those i me my you your we us
    our he she they them his her their not no too also just very can could will would should
    shall may might must please there here what which who whom when where why how all any some
    og eller men hvis så af til i på ved for med fra som er var være været bliver blev har havde
    det den de dem denne dette disse jeg mig min mit mine du dig din dit dine vi os vores han
    hun hans hendes deres ikke også bare meget kan kunne vil ville skal skulle må måtte der
    her hvad hvilken hvem hvornår hvor hvorfor hvordan alle nogle en et at
    """.split()  # noqa: SIM905
)


def normalise(text: str) -> list[str]:
    """Lowercase, drop punctuation and Danish/English stop words; keep token order."""
    return [t for t in _WORD.findall(text.lower()) if t not in STOP_WORDS]


def _typed_text(content: Any) -> str | None:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return None
    parts: list[str] = []
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "text":
            return None  # tool results, images and the like: not typed by the owner
        text = block.get("text")
        if not isinstance(text, str):
            return None
        parts.append(text)
    return "\n".join(parts)


def _prompt(obj: Any, fallback_session: str) -> tuple[datetime, str, str] | None:
    if not isinstance(obj, dict) or obj.get("type") != "user":
        return None
    if obj.get("isSidechain") or obj.get("isMeta"):
        return None
    msg = obj.get("message")
    if not isinstance(msg, dict) or msg.get("role") != "user":
        return None
    text = _typed_text(msg.get("content"))
    if text is None:
        return None
    text = text.strip()
    if not text or len(text) > MAX_PROMPT_CHARS or "```" in text or text.startswith("<"):
        return None
    if text.startswith(INTERRUPT_PREFIX):
        return None
    ts = _parse_ts(obj.get("timestamp"))
    if ts is None:
        return None
    sid = obj.get("sessionId")
    return ts, sid if isinstance(sid, str) and sid else fallback_session, text


def iter_user_prompts(path: Path) -> Iterator[tuple[datetime, str, str]]:
    """Yield (timestamp, session, text) for the owner's typed messages in one transcript."""
    try:
        fh = path.open(encoding="utf-8", errors="replace")
    except OSError:
        return
    with fh:
        for line in fh:
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            got = _prompt(obj, path.stem)
            if got is not None:
                yield got
