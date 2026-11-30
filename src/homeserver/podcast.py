"""The spoken brief as a private podcast: episode listing and the RSS 2.0 feed (iTunes tags)."""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape, quoteattr

_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.mp3$")
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
AUDIO_PREFIX = "/brief/audio/"
FEED_TITLE = "Hub morning brief"


@dataclass(frozen=True)
class Episode:
    day: date
    size: int


def list_episodes(directory: Path) -> list[Episode]:
    """Dated MP3 files in the folder, newest first; a missing folder means no episodes."""
    if not directory.is_dir():
        return []
    found: list[Episode] = []
    for path in directory.iterdir():
        match = _FILE_RE.match(path.name)
        if match is None:
            continue
        try:
            found.append(Episode(date.fromisoformat(match.group(1)), path.stat().st_size))
        except (ValueError, OSError):
            continue
    return sorted(found, key=lambda e: e.day, reverse=True)


def audio_path(day: date) -> str:
    return f"{AUDIO_PREFIX}{day.isoformat()}.mp3"


def todays_audio_url(directory: Path, today: date) -> str | None:
    """The path of today's MP3 if the nightly job has written it, else None."""
    return audio_path(today) if (directory / f"{today.isoformat()}.mp3").is_file() else None


def build_feed(episodes: list[Episode], *, base_url: str, token: str, built_at: datetime) -> str:
    """RSS 2.0 with one item per stored MP3; each enclosure URL carries the feed token."""
    base = base_url.rstrip("/")
    query = f"?token={quote(token, safe='')}"
    items: list[str] = []
    for ep in episodes:
        url = f"{base}{audio_path(ep.day)}{query}"
        published = datetime.combine(ep.day, time(6, 30), tzinfo=UTC)
        items.append(
            "<item>"
            f"<title>Morning brief {ep.day.isoformat()}</title>"
            f'<guid isPermaLink="false">brief-{ep.day.isoformat()}@homeserver</guid>'
            f"<pubDate>{format_datetime(published)}</pubDate>"
            f'<enclosure url={quoteattr(url)} length="{ep.size}" type="audio/mpeg"/>'
            "<itunes:explicit>false</itunes:explicit>"
            "</item>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">'
        "<channel>"
        f"<title>{escape(FEED_TITLE)}</title>"
        f"<link>{escape(base)}/</link>"
        "<description>The day read out loud, made on the home server.</description>"
        "<language>en</language>"
        f"<lastBuildDate>{format_datetime(built_at.astimezone(UTC))}</lastBuildDate>"
        "<itunes:author>Hub</itunes:author>"
        "<itunes:explicit>false</itunes:explicit>"
        "<itunes:block>Yes</itunes:block>" + "".join(items) + "</channel></rss>\n"
    )
