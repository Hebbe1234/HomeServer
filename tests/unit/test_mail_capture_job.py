import contextlib
import imaplib
import logging
from datetime import UTC, datetime
from email.message import EmailMessage
from types import SimpleNamespace

from homeserver.core.config import Settings
from homeserver.mail_capture_job import poll_mailbox
from tests.helpers import FixedClock

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def _settings(**kw) -> Settings:
    base = {
        "database_url": "postgresql://x/y",
        "home_lat": 1.0,
        "home_lon": 1.0,
        "mail_capture_enabled": True,
        "mail_imap_host": "imap.example.com",
        "mail_imap_user": "hub@example.com",
        "mail_imap_password": "s3cret-pw",
        "mail_allowed_senders": "r.hebsgaard@gmail.com, rhb@kmd.dk",
    }
    base.update(kw)
    return Settings(**base)  # type: ignore[arg-type]


def _mail(sender: str, subject: str, body: str) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = "hub@example.com"
    msg["Subject"] = subject
    msg.set_content(body)
    return msg.as_bytes()


class FakeImap:
    def __init__(self, messages: list[bytes], fail_login: bool = False) -> None:
        self.messages = {str(i + 1): m for i, m in enumerate(messages)}
        self.fail_login = fail_login
        self.calls: list[tuple] = []
        self.logged_in = False
        self.moved: list[str] = []
        self.seen: list[str] = []
        self.deleted: list[str] = []

    def login(self, user, password):
        self.calls.append(("login",))
        self.logged_in = True
        if self.fail_login:
            raise imaplib.IMAP4.error("LOGIN failed")
        return "OK", []

    def select(self, mailbox="INBOX"):
        return "OK", [b"1"]

    def search(self, charset, *criteria):
        return "OK", [" ".join(self.messages).encode()]

    def fetch(self, num, spec):
        raw = self.messages[num.decode() if isinstance(num, bytes) else num]
        return "OK", [(b"1 (BODY[] {1}", raw), b")"]

    def create(self, name):
        return "OK", []

    def store(self, num, op, flags):
        num = num.decode() if isinstance(num, bytes) else num
        (self.deleted if "Deleted" in flags else self.seen).append(num)
        return "OK", []

    def copy(self, num, name):
        self.moved.append(num.decode() if isinstance(num, bytes) else num)
        return "OK", []

    def expunge(self):
        return "OK", []

    def logout(self):
        return "BYE", []


class FakeRepo:
    def __init__(self) -> None:
        self.rows: list[SimpleNamespace] = []
        self.session = SimpleNamespace(commit=lambda: None)

    def find_recent_capture_by_url(self, url, since):
        return next((r for r in self.rows if r.url == url), None)

    def add_capture(self, *, kind, text, url, app, at):
        row = SimpleNamespace(id=len(self.rows) + 1, kind=kind, text=text, url=url, app=app)
        self.rows.append(row)
        return row


def _poll(messages, repo=None, imap=None, **settings_kw):
    repo = repo or FakeRepo()
    imap = imap or FakeImap(messages)
    created = poll_mailbox(repo, _settings(**settings_kw), FixedClock(NOW), lambda: imap)
    return repo, imap, created


def test_disabled_or_unconfigured_never_connects():
    for kw in (
        {"mail_capture_enabled": False},
        {"mail_imap_host": None},
        {"mail_imap_password": None},
        {"mail_allowed_senders": ""},
    ):
        _, imap, created = _poll([_mail("rhb@kmd.dk", "x", "y")], **kw)
        assert created == [] and imap.calls == []


def test_allowed_mail_captured_and_moved_to_done():
    repo, imap, created = _poll([_mail("rhb@kmd.dk", "Read", "see https://example.com/a")])
    assert [(r.kind, r.url, r.app) for r in repo.rows] == [
        ("link", "https://example.com/a", "mail")
    ]
    assert created == [(1, "https://example.com/a")]
    assert imap.moved == ["1"] and imap.deleted == ["1"] and imap.seen == ["1"]


def test_unknown_sender_left_unread_and_untouched():
    repo, imap, created = _poll([_mail("evil@example.org", "Hi", "https://evil.example")])
    assert repo.rows == [] and created == []
    assert imap.seen == [] and imap.moved == [] and imap.deleted == []


def test_duplicate_link_not_captured_twice():
    m = _mail("rhb@kmd.dk", "again", "https://example.com/dup")
    repo, imap, created = _poll([m, m])
    assert len(repo.rows) == 1 and len(created) == 1
    assert imap.moved == ["1", "2"]  # the duplicate is still handled, not left to loop


def test_empty_mail_marked_seen_not_captured():
    repo, imap, created = _poll([_mail("rhb@kmd.dk", "", "")])
    assert repo.rows == [] and created == []
    assert imap.seen == ["1"] and imap.moved == ["1"]


def test_login_failure_propagates_without_leaking_password(caplog):
    imap = FakeImap([], fail_login=True)
    caplog.set_level(logging.DEBUG)
    with contextlib.suppress(imaplib.IMAP4.error):
        _poll([], imap=imap)
    assert "s3cret-pw" not in caplog.text


def test_one_bad_message_does_not_stop_others():
    good = _mail("rhb@kmd.dk", "ok", "https://example.com/ok")
    repo, _imap, _created = _poll([b"\xff\xfe not a mail", good])
    assert [r.url for r in repo.rows if r.url] == ["https://example.com/ok"]
