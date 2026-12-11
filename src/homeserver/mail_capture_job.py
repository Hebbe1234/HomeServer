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
FOLDERS = ("INBOX", "Junk")
MAIL_CAPTURE_MINUTES = 5


def _configured(settings: Settings) -> bool:
    return bool(
        settings.mail_capture_enabled
        and settings.mail_imap_host
        and settings.mail_imap_user
        and settings.mail_imap_password
        and settings.mail_allowed_sender_list
    )


IMAP_TIMEOUT_SECONDS = 30


def _connect(settings: Settings) -> imaplib.IMAP4:
    return imaplib.IMAP4_SSL(
        settings.mail_imap_host or "", settings.mail_imap_port, timeout=IMAP_TIMEOUT_SECONDS
    )


def _fetch(imap: imaplib.IMAP4, uid: str, spec: str) -> bytes | None:
    _, data = imap.uid("FETCH", uid, spec)
    for part in data:
        if isinstance(part, tuple) and isinstance(part[1], bytes):
            return part[1]
    return None


def _file_away(imap: imaplib.IMAP4, folder: str, handled: list[str]) -> None:
    """Mark handled mail read and move it to Done; delete only what was copied there."""
    imap.select(f'"{folder}"')
    copied: list[str] = []
    for uid in handled:
        imap.uid("STORE", uid, "+FLAGS", "\\Seen")
        typ, _ = imap.uid("COPY", uid, DONE_FOLDER)
        if typ == "OK":  # a refused copy must never lead to a delete
            imap.uid("STORE", uid, "+FLAGS", "\\Deleted")
            copied.append(uid)
    if copied:
        imap.uid("EXPUNGE", ",".join(copied))  # only our messages, never another client's


def poll_mailbox(
    repo: Repository,
    settings: Settings,
    clock: Clock,
    imap_factory: Callable[[], imaplib.IMAP4] | None = None,
    before_commit: Callable[[list[tuple[int, str | None]]], None] | None = None,
) -> list[tuple[int, str | None]]:
    """Capture new mail from allowed senders; return (capture id, url) for each new capture.

    Everything in the inbox (and in Junk, where a new mailbox's first mails often land) is
    unprocessed, read or not, because handled mail is moved to `Done`. Only the headers of mail
    from other senders are ever downloaded, and it is never touched.

    Two phases so no mail is lost: first read the mail and store the captures and commit
    (`before_commit` runs just before, for the search index); only then mark the mail read and
    move it to `Done`. A failure in the second phase is logged and leaves the committed captures
    alone; the mail is picked up again next time (a link is not captured twice, within 24 hours).
    A login or connection error in the first phase propagates to the caller.
    """
    if not _configured(settings):
        return []
    imap = (imap_factory or (lambda: _connect(settings)))()
    created: list[tuple[int, str | None]] = []
    handled: dict[str, list[str]] = {}
    try:
        imap.login(settings.mail_imap_user or "", settings.mail_imap_password or "")
        imap.create(DONE_FOLDER)  # harmless when it already exists
        allowed = settings.mail_allowed_sender_list
        now = clock.now()
        for folder in FOLDERS:
            typ, _ = imap.select(f'"{folder}"')
            if typ != "OK":
                continue  # e.g. no Junk folder on this provider
            _, found = imap.uid("SEARCH", "ALL")
            for uid in (found[0] or b"").decode().split():
                try:
                    head = _fetch(imap, uid, "(BODY.PEEK[HEADER.FIELDS (FROM)])")
                    if head is None or not sender_allowed(message_parts(head)[0], allowed):
                        continue
                    raw = _fetch(imap, uid, "(BODY.PEEK[])")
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
                    handled.setdefault(folder, []).append(uid)
                except Exception as exc:
                    logger.warning("mail capture: message skipped (%s)", type(exc).__name__)
        if created and before_commit is not None:
            before_commit(created)
        repo.session.commit()
        for folder, uids in handled.items():
            try:
                _file_away(imap, folder, uids)
            except Exception as exc:
                logger.warning("mail capture: could not file mail away (%s)", type(exc).__name__)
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

            def index_captures(_created: list[tuple[int, str | None]]) -> None:
                reindex(repo, ["capture"], ZoneInfo(settings.timezone))

            try:
                created = poll_mailbox(repo, settings, clock, imap_factory, index_captures)
            except Exception as exc:
                repo.session.rollback()
                logger.error("mail capture failed (%s)", type(exc).__name__)
                repo.add_run(SOURCE, started, False, 0, type(exc).__name__)
                repo.session.commit()
                return []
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
