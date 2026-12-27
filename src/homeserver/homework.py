"""Homework desk: which `lektie` tasks wait for a research comment (pure rule).

A task labelled `lektie` hands a look-it-up errand to an agent. The queue holds the tasks that
have no answer yet and are safe to search the web for: anything with a description, a name,
an address, an amount of money or a phone number or e-mail in the title stays out, and is
reported with the reason instead.
"""

import re
from collections.abc import Collection
from dataclasses import dataclass

DEFAULT_LIMIT = 3

_STREET = r"(vej|gade|allé|alle|plads|stræde|vænge|boulevard|torv|park|road|street|avenue)"
_MONEY = re.compile(
    r"(\d[\d.,]*\s*(kr\b|kr\.|dkk|eur|usd|€|\$|,-)|(\bkr\.?|dkk|€|\$)\s*\d)", re.IGNORECASE
)
_ADDRESS = re.compile(rf"\b\w*{_STREET}\w*\s+\d+|\b\d{{4}}\s+[A-ZÆØÅ][a-zæøå]+", re.IGNORECASE)
_CONTACT = re.compile(r"[\w.+-]+@[\w-]+\.\w+|(?<!\d)(\+?\d[\d ]{6,}\d)(?!\d)")


@dataclass(frozen=True)
class HomeworkTask:
    id: str
    content: str
    labels: tuple[str, ...]
    has_description: bool = False


@dataclass(frozen=True)
class SkippedTask:
    id: str
    content: str
    skip_reason: str


@dataclass(frozen=True)
class HomeworkQueue:
    queue: list[HomeworkTask]  # at most `limit`, newest first
    skipped: list[SkippedTask]  # unanswered `lektie` tasks that must not be researched


def skip_reason(task: HomeworkTask, skip_words: Collection[str] = ()) -> str | None:
    """Why this task must not be researched, or None when it is safe."""
    if task.has_description:
        return "description"
    text = task.content.casefold()
    if any(w and w.casefold() in text for w in skip_words):
        return "skip word"
    if _MONEY.search(task.content):
        return "money"
    if _ADDRESS.search(task.content):
        return "address"
    if _CONTACT.search(task.content):
        return "contact"
    return None


def _newest_first(task: HomeworkTask) -> tuple[int, str]:
    # Todoist ids grow with creation time, so the highest id is the newest task.
    return (int(task.id) if task.id.isdigit() else -1, task.id)


def homework_queue(
    tasks: list[HomeworkTask],
    answered: Collection[str],
    limit: int = DEFAULT_LIMIT,
    label: str = "lektie",
    skip_words: Collection[str] = (),
) -> HomeworkQueue:
    """Unanswered tasks carrying `label`: the first `limit` safe ones, plus the skipped ones."""
    wanted = label.casefold()
    open_tasks = [
        t for t in tasks if t.id not in answered and any(x.casefold() == wanted for x in t.labels)
    ]
    open_tasks.sort(key=_newest_first, reverse=True)
    queue: list[HomeworkTask] = []
    skipped: list[SkippedTask] = []
    for task in open_tasks:
        reason = skip_reason(task, skip_words)
        if reason is not None:
            skipped.append(SkippedTask(task.id, task.content, reason))
        elif len(queue) < limit:
            queue.append(task)
    return HomeworkQueue(queue, skipped)
