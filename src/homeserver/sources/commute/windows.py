from datetime import time

HOME_TO_WORK = "home_to_work"
WORK_TO_HOME = "work_to_home"
DEFAULT_WINDOWS_SPEC = "06:30-08:30=home_to_work,15:00-17:30=work_to_home"

Window = tuple[time, time, str]


def _parse_time(text: str) -> time:
    hours, sep, minutes = text.strip().partition(":")
    if not sep:
        raise ValueError(f"bad time {text!r}, expected HH:MM")
    return time(int(hours), int(minutes))


def parse_windows(spec: str) -> tuple[Window, ...]:
    """Parse "HH:MM-HH:MM=direction,..." into weekday windows (start inclusive, end exclusive)."""
    windows: list[Window] = []
    for part in spec.split(","):
        if not part.strip():
            continue
        span, sep, direction = part.partition("=")
        start_text, dash, end_text = span.partition("-")
        direction = direction.strip()
        if not sep or not dash or direction not in (HOME_TO_WORK, WORK_TO_HOME):
            raise ValueError(
                f"bad commute window {part.strip()!r}, "
                "expected HH:MM-HH:MM=home_to_work|work_to_home"
            )
        start, end = _parse_time(start_text), _parse_time(end_text)
        if start >= end:
            raise ValueError(f"commute window {part.strip()!r} must start before it ends")
        windows.append((start, end, direction))
    return tuple(windows)
