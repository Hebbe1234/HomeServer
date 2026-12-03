from collections.abc import Mapping
from typing import TYPE_CHECKING

from homeserver.sources.todoist.client import TodoistTask

if TYPE_CHECKING:
    from homeserver.core.config import Settings


def parse_label_durations(spec: str) -> dict[str, int]:
    """Parse `quick=15,admin=30` into label -> minutes. Blank gives no defaults."""
    result: dict[str, int] = {}
    for part in (p.strip() for p in spec.split(",")):
        if not part and not spec.strip():
            break
        label, sep, minutes = part.partition("=")
        label = label.strip()
        if not sep or not label or not minutes.strip().isdigit() or int(minutes) <= 0:
            raise ValueError('must look like "label=minutes,label=minutes" with minutes above 0')
        result.setdefault(label, int(minutes))
    return result


def effective_duration(
    task: TodoistTask | Mapping[str, object], settings: "Settings"
) -> int | None:
    """Explicit task duration, else the first label with a configured default, else None."""
    if isinstance(task, TodoistTask):
        explicit, labels = task.duration_minutes, task.labels
    else:
        raw = task.get("duration_minutes")
        explicit = raw if isinstance(raw, int) and not isinstance(raw, bool) else None
        raw_labels = task.get("labels")
        labels = (
            [x for x in raw_labels if isinstance(x, str)] if isinstance(raw_labels, list) else []
        )
    if explicit is not None:
        return explicit
    defaults = settings.pencil_label_duration_map
    return next((defaults[label] for label in labels if label in defaults), None)
