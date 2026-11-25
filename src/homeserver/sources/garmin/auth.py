"""Garmin token storage and the "is the source enabled" predicate. Never logs secrets."""

import os
from pathlib import Path

from homeserver.core.config import Settings


def write_token(path: Path, token: str) -> None:
    """Write the token file with mode 600 (created that way, never briefly world-readable)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)  # also tightens a pre-existing file
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            fd = -1
            f.write(token)
    finally:
        if fd != -1:
            os.close(fd)


def read_token(path: Path) -> str | None:
    """The stored token, or None when the file is missing, unreadable or empty."""
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return text or None


def garmin_enabled(settings: Settings) -> bool:
    """On when a token file exists, or when both email and password are set."""
    if read_token(Path(settings.garmin_token_file)) is not None:
        return True
    return settings.garmin_email is not None and settings.garmin_password is not None
