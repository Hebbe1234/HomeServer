import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime

import httpx

TIMEOUT_SECONDS = 15.0
CATALOG_PATH = "/catalog/v2/entries"

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class ArkFetchError(Exception):
    """The Kiwix catalog could not be read."""


@dataclass(frozen=True)
class ArkBook:
    name: str  # kiwix book name incl. flavour, e.g. wikipedia_da_all_maxi
    size_bytes: int | None
    article_count: int | None
    zim_date: date


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


def _date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def parse_catalog(text: str) -> list[ArkBook]:
    """The books of a Kiwix OPDS feed. Entries without a name or a zim date are skipped."""
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ArkFetchError("the catalog has a DOCTYPE or ENTITY declaration")
    try:
        root = ET.fromstring(text)  # noqa: S314 - DOCTYPE/ENTITY rejected above
    except ET.ParseError as exc:
        raise ArkFetchError(f"the catalog is not valid XML: {exc}") from None
    if _local(root.tag) != "feed":
        raise ArkFetchError("the catalog is not an OPDS feed")
    books: list[ArkBook] = []
    for entry in root:
        if _local(entry.tag) != "entry":
            continue
        fields: dict[str, str] = {}
        size: int | None = None
        for child in entry:
            tag = _local(child.tag)
            if tag == "link" and child.get("type") == "application/x-zim":
                size = _int(child.get("length"))
            elif tag in {"name", "flavour", "articleCount", "updated"}:
                fields[tag] = (child.text or "").strip()
        zim_date = _date(fields.get("updated"))
        if not fields.get("name") or zim_date is None:
            continue
        name = fields["name"] + (f"_{fields['flavour']}" if fields.get("flavour") else "")
        books.append(ArkBook(name, size, _int(fields.get("articleCount")), zim_date))
    return books


async def fetch_books(client: httpx.AsyncClient, base_url: str) -> list[ArkBook]:
    try:
        response = await client.get(f"{base_url.rstrip('/')}{CATALOG_PATH}", params={"count": 100})
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise ArkFetchError(f"the Kiwix catalog could not be read: {type(exc).__name__}") from None
    return parse_catalog(response.text)
