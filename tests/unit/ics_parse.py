"""A tiny RFC 5545 reader for tests: unfolds lines and returns the VEVENTs as dicts."""


def unfold(text: str) -> list[str]:
    assert text.endswith("\r\n")
    assert "\n" not in text.replace("\r\n", "")
    lines: list[str] = []
    for raw in text[:-2].split("\r\n"):
        assert len(raw.encode()) <= 75, raw
        if raw.startswith(" "):
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def unescape(value: str) -> str:
    out, i = [], 0
    while i < len(value):
        if value[i] == "\\":
            nxt = value[i + 1]
            out.append("\n" if nxt in "nN" else nxt)
            i += 2
        else:
            out.append(value[i])
            i += 1
    return "".join(out)


def parse(text: str) -> tuple[dict[str, str], list[dict[str, str]]]:
    """(calendar properties, events); keys keep their parameters, e.g. DTSTART;VALUE=DATE."""
    lines = unfold(text)
    assert lines[0] == "BEGIN:VCALENDAR" and lines[-1] == "END:VCALENDAR"
    cal: dict[str, str] = {}
    events: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    in_alarm = False
    for line in lines[1:-1]:
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT":
            assert current is not None
            events.append(current)
            current = None
        elif line in ("BEGIN:VALARM", "END:VALARM"):
            assert current is not None
            in_alarm = line == "BEGIN:VALARM"
        else:
            key, _, value = line.partition(":")
            target = cal if current is None else current
            if in_alarm:
                key = "ALARM-" + key
            target[key] = unescape(value) if key.endswith(("SUMMARY", "DESCRIPTION")) else value
    return cal, events
