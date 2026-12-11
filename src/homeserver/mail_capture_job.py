"""Poll the dedicated mailbox and turn mail from the allow-listed senders into captures.

Off unless HOMESERVER_MAIL_CAPTURE_ENABLED is true and the IMAP host, user, password and sender
list are all set; otherwise nothing connects. Mail from anyone else is left unread and untouched,
and neither its content nor the password is ever logged.
"""

import asyncio
import contextlib
import imaplib
import logging
from collections.abc import Awaitable, Callable
from zoneinfo import ZoneInfo

from homeserver.api.capture import DUPLICATE_WINDOW
from homeserver.core.clock import Clock
from homeserver.core.config import Settings
from homeserver.mail_capture import mail_to_capture, message_parts, sender_allowed
from homeserver.search.indexer import reindex
from homeserver.store.db import OpenRepo
from homeserver.store.repo import Repository

logger = logging.getLogger(__name__)

SOURCE = "mail_capture"
DONE_FOLDER = "Done"
MAIL_CAPTURE_MINUTES = 5


def _configured(settings: Settings) -> bool:
    return bool(
        settings.mail_capture_enabled
        and settings.mail_imap_host
        and settings.mail_imap_user
        and settings.mail_imap_password
        and settings.mail_allowed_sender_list
    )


def _connect(settings: Settings) -> imaplib.IMAP4:
    return imaplib.IMAP4_SSL(settings.mail_imap_host or "", settings.mail_imap_port)


def _raw_message(imap: imaplib.IMAP4, num: str) -> bytes | None:
    _, data = imap.fetch(num, "(BODY.PEEK[])")
    for part in data:
        if isinstance(part, tuple) and isinstance(part[1], bytes):
            return part[1]
    return None


def poll_mailbox(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    imap_factory: Callable[[], imaplib.IMAP4] | None = None,
) -> list[tuple[int, str | None]]:
    """Capture new mail from allowed senders; return (capture id, url) for each new capture.

    Handled mail (captured, duplicate or empty) is marked read and moved to `Done`; mail from
    other senders is not touched. A login or connection error propagates to the caller.
    """
    if not _configured(settings):
        return []
    imap = (imap_factory or (lambda: _connect(settings)))()
    created: list[tuple[int, str | None]] = []
    try:
        imap.login(settings.mail_imap_user or "", settings.mail_imap_password or "")
        imap.select("INBOX")
        imap.create(DONE_FOLDER)  # harmless when it already exists
        _, found = imap.search(None, "UNSEEN")
        numbers = (found[0] or b"").decode().split()
        allowed = settings.mail_allowed_sender_list
        now = clock.now()
        moved = False
        for num in numbers:
            try:
                raw = _raw_message(imap, num)
                if raw is None:
                    continue
                sender, subject, body = message_parts(raw)
                if not sender_allowed(sender, allowed):
                    continue
                capture = mail_to_capture(subject, body)
                if capture is not None:
                    existing = (
                        repo.find_recent_capture_by_url(capture.url, now - DUPLICATE_WINDOW)
                        if capture.url is not None
                        else None
                    )
                    if existing is None:
                        row = repo.add_capture(
                            kind="link" if capture.url is not None else "text",
                            text=capture.text,
                            url=capture.url,
                            app=capture.app,
                            at=now,
                        )
                        created.append((row.id, row.url))
                imap.store(num, "+FLAGS", "\\Seen")
                imap.copy(num, DONE_FOLDER)
                imap.store(num, "+FLAGS", "\\Deleted")
                moved = True
            except Exception as exc:
                logger.warning("mail capture: message skipped (%s)", type(exc).__name__)
        if moved:
            imap.expunge()
    finally:
        with contextlib.suppress(Exception):  # the connection may already be gone
            imap.logout()
    return created


def make_mail_capture_job(
    settings: Settings,
    open_repo: OpenRepo,
    clock: Clock,
    archiver: Callable[[int, str], Awaitable[None]],
    imap_factory: Callable[[], imaplib.IMAP4] | None = None,
) -> Callable[[], Awaitable[None]]:
    def run_once() -> list[tuple[int, str | None]]:
        started = clock.now()
        with open_repo() as repo:
            try:
                created = poll_mailbox(repo, settings, clock, imap_factory)
            except Exception as exc:
                repo.session.rollback()
                logger.error("mail capture failed (%s)", type(exc).__name__)
                repo.add_run(SOURCE, started, False, 0, type(exc).__name__)
                repo.session.commit()
                return []
            if created:
                reindex(repo, ["capture"], ZoneInfo(settings.timezone))
            repo.add_run(SOURCE, started, True, len(created), None)
            repo.session.commit()
            return created

    async def job() -> None:
        if not _configured(settings):
            return
        created = await asyncio.to_thread(run_once)
        for capture_id, url in created:
            if url is not None:
                await archiver(capture_id, url)

    return job
