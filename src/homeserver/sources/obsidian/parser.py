"""Parse one Obsidian Markdown file into a `Note`.

Pure and tolerant: bad YAML frontmatter is ignored, code fences and inline code never yield tags
or links, Danish characters and CRLF line endings parse like anything else.
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import yaml

PRIVATE_TAG = "private"

_FRONTMATTER = re.compile(r"\A---[ \t]*\n(.*?)\n(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.DOTALL)
_FENCE = re.compile(r"^[ \t]*(```|~~~).*?^[ \t]*\1[^\n]*$|^[ \t]*(```|~~~).*\Z", re.DOTALL | re.M)
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_TAG = re.compile(r"(?<![\w/&#\[])#([\w][\w/-]*)")
_WIKILINK = re.compile(r"!?\[\[([^\[\]\n]+)\]\]")
_H1 = re.compile(r"^#[ \t]+(.+?)[ \t]*#*[ \t]*$", re.M)


@dataclass(frozen=True)
class Note:
    path: str  # posix path relative to the vault root
    title: str
    tags: tuple[str, ...]
    links: tuple[str, ...]
    mtime: datetime
    sha: str
    text: str
    private: bool


def _split_frontmatter(content: str) -> tuple[dict[str, object], str]:
    match = _FRONTMATTER.match(content)
    if match is None:
        return {}, content
    body = content[match.end() :]
    try:
        data = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return {}, body
    return (data if isinstance(data, dict) else {}), body


def _clean_tag(raw: object) -> str | None:
    if not isinstance(raw, str | int | float) or isinstance(raw, bool):
        return None
    tag = str(raw).strip().lstrip("#").strip("/")
    return tag or None


def _frontmatter_tags(meta: dict[str, object]) -> list[str]:
    raw = meta.get("tags", meta.get("tag"))
    if isinstance(raw, str):
        items: list[object] = [p for p in re.split(r"[,\s]+", raw) if p]
    elif isinstance(raw, list):
        items = list(raw)
    else:
        return []
    return [t for t in (_clean_tag(i) for i in items) if t]


def _is_true(value: object) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "ja", "1"}
    return value is True or value == 1


def _strip_code(body: str) -> str:
    return _INLINE_CODE.sub(" ", _FENCE.sub(" ", body))


def _parse_links(prose: str) -> list[str]:
    links: list[str] = []
    for raw in _WIKILINK.findall(prose):
        target = raw.split("|", 1)[0].split("#", 1)[0].strip()
        if target and target not in links:
            links.append(target)
    return links


def parse_note(path: str, raw: bytes, mtime: datetime | float) -> Note:
    """`path` is relative to the vault root and used for the title fallback."""
    content = raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    content = content.removeprefix("\ufeff")
    meta, body = _split_frontmatter(content)
    prose = _strip_code(body)

    tags = _frontmatter_tags(meta)
    for found in _TAG.findall(prose):
        tag = found.strip("/-")
        if tag and not tag.isdigit() and tag not in tags:
            tags.append(tag)
    tags = list(dict.fromkeys(tags))

    h1 = _H1.search(prose)
    title = h1.group(1).strip() if h1 else Path(path).stem
    when = mtime if isinstance(mtime, datetime) else datetime.fromtimestamp(mtime, UTC)
    private = _is_true(meta.get("private")) or any(t.lower() == PRIVATE_TAG for t in tags)
    return Note(
        path=path,
        title=title,
        tags=tuple(tags),
        links=tuple(_parse_links(prose)),
        mtime=when.astimezone(UTC),
        sha=hashlib.sha256(raw).hexdigest(),
        text=body.strip(),
        private=private,
    )
