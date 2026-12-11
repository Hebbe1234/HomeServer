"""Turn a mail sent to the hub's mailbox into a capture.

See docs/superpowers/specs/2026-12-11-mail-capture-design.md.
"""

from collections.abc import Sequence
from email import message_from_bytes, policy
from email.message import EmailMessage, Message
from email.utils import parseaddr
from html.parser import HTMLParser
from typing import Any

from homeserver.api.capture import MAX_TEXT, CaptureIn, share_to_capture

MAIL_APP = "mail"


def sender_allowed(from_header: str, allowed: list[str]) -> bool:
    """True when the address in a From header is exactly one of the allowed addresses."""
    address = parseaddr(from_header)[1].strip().lower()
    return bool(address) and address in {a.strip().lower() for a in allowed if a.strip()}


def mail_to_capture(subject: str, body: str) -> CaptureIn | None:
    """Map a mail to a capture, or None when it has nothing worth keeping."""
    subject, body = subject.strip(), body.strip()
    if not subject and not body:
        return None
    capture = share_to_capture(title=subject, text=body[:MAX_TEXT], url="")
    if capture.text is None and capture.url is None:
        return None
    return capture.model_copy(update={"app": MAIL_APP})


class _Text(HTMLParser):
    """Visible text of an HTML mail, keeping link targets so a link is not lost."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "a":
            href = dict(attrs).get("href")
            if href and href.lower().startswith(("http://", "https://")):
                self.parts.append(f" {href} ")
        elif tag in ("br", "p", "div", "li"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def _html_to_text(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    return "".join(parser.parts)


def _single_sender(msg: Message) -> str:
    """The one From address, or "" when the header is missing, repeated, malformed or lists
    several addresses. A header the parser had to repair (a display name that looks like an
    address, an address in a comment) is rejected, because the repaired value is not what a
    mail server delivers from."""
    headers = msg.get_all("From", [])
    if len(headers) != 1:
        return ""
    header = headers[0]
    if getattr(header, "defects", None):
        return ""
    addresses: Sequence[Any] = getattr(header, "addresses", ())
    if len(addresses) != 1:
        return ""
    return str(addresses[0].addr_spec).strip().lower()


def message_parts(raw: bytes) -> tuple[str, str, str]:
    """Return (from address, subject, plain text body); HTML-only mail is stripped to text."""
    msg = message_from_bytes(raw, policy=policy.default)
    sender = _single_sender(msg)
    subject = str(msg.get("Subject", "")).strip()
    body = ""
    if isinstance(msg, EmailMessage):
        plain = msg.get_body(preferencelist=("plain",))
        if plain is not None:
            body = str(plain.get_content())
        else:
            html = msg.get_body(preferencelist=("html",))
            if html is not None:
                body = _html_to_text(str(html.get_content()))
    return sender, subject, body.strip()
