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
    """Just enough of imaplib's UID API. UIDs are unique strings: INBOX "1".., Junk "101"..."""

    def __init__(
        self,
        messages: list[bytes],
        junk: list[bytes] | None = None,
        fail_login: bool = False,
        copy_ok: bool = True,
        fail_fetch: frozenset[str] = frozenset(),
        fail_expunge: bool = False,
    ) -> None:
        self.boxes = {
            "INBOX": {str(i + 1): m for i, m in enumerate(messages)},
            "Junk": {str(i + 101): m for i, m in enumerate(junk or [])},
        }
        self.box = "INBOX"
        self.fail_login, self.copy_ok = fail_login, copy_ok
        self.fail_fetch, self.fail_expunge = fail_fetch, fail_expunge
        self.calls: list[tuple] = []
        self.searches: list[str] = []
        self.fetches: list[tuple[str, str]] = []
        self.moved: list[str] = []
        self.seen: list[str] = []
        self.deleted: list[str] = []
        self.expunged: list[str] = []
        self.log: list[str] = []  # order of server-side changes

    @property
    def messages(self) -> dict[str, bytes]:
        return self.boxes[self.box]

    def login(self, user, password):
        self.calls.append(("login",))
        if self.fail_login:
            raise imaplib.IMAP4.error("LOGIN failed")
        return "OK", []

    def select(self, mailbox="INBOX", readonly=False):
        name = mailbox.strip('"')
        if name not in self.boxes:
            return "NO", [b"no such mailbox"]
        self.box = name
        return "OK", [b"1"]

    def create(self, name):
        return "OK", []

    def uid(self, command, *args):
        command = command.upper()
        if command == "SEARCH":
            self.searches.append(args[-1])
            return "OK", [" ".join(self.messages).encode()]
        if command == "FETCH":
            uid, spec = args
            self.fetches.append((uid, spec))
            if uid in self.fail_fetch:
                raise imaplib.IMAP4.abort("connection dropped")
            raw = self.messages[uid]
            if "HEADER" in spec:
                raw = raw.split(b"\n\n", 1)[0].replace(b"\r\n\r\n", b"") + b"\r\n\r\n"
            return "OK", [(b"1 (UID " + uid.encode() + b" BODY[] {1}", raw), b")"]
        if command == "STORE":
            uid, _op, flags = args
            (self.deleted if "Deleted" in flags else self.seen).append(uid)
            self.log.append(f"store {uid} {flags}")
            return "OK", []
        if command == "COPY":
            if not self.copy_ok:
                return "NO", [b"quota"]
            self.moved.append(args[0])
            self.log.append(f"copy {args[0]}")
            return "OK", []
        if command == "EXPUNGE":
            if self.fail_expunge:
                raise imaplib.IMAP4.abort("connection dropped")
            self.expunged.extend(args[0].split(","))
            self.log.append("expunge")
            return "OK", []
        raise AssertionError(command)

    def logout(self):
        return "BYE", []


class FakeRepo:
    def __init__(self, imap: "FakeImap | None" = None) -> None:
        self.rows: list[SimpleNamespace] = []
        self.runs: list[tuple] = []
        self.commits = 0
        self.rollbacks = 0
        self.imap = imap
        self.log_at_commit: list[str] | None = None
        self.session = SimpleNamespace(commit=self._commit, rollback=self._rollback)

    def _commit(self) -> None:
        self.commits += 1
        if self.imap is not None and self.log_at_commit is None:
            self.log_at_commit = list(self.imap.log)

    def _rollback(self) -> None:
        self.rollbacks += 1

    def add_run(self, source, started_at, ok, records, error, backfill=False):
        self.runs.append((source, ok, records, error))

    def find_recent_capture_by_url(self, url, since):
        return next((r for r in self.rows if r.url == url), None)

    def add_capture(self, *, kind, text, url, app, at):
        row = SimpleNamespace(id=len(self.rows) + 1, kind=kind, text=text, url=url, app=app)
        self.rows.append(row)
        return row


def _poll(messages, repo=None, imap=None, **settings_kw):
    imap = imap or FakeImap(messages)
    repo = repo or FakeRepo(imap)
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
    bad = _mail("rhb@kmd.dk", "boom", "https://example.com/boom")
    imap = FakeImap([bad, good], fail_fetch=frozenset({"1"}))
    repo, imap, _created = _poll([], imap=imap)
    assert [r.url for r in repo.rows] == ["https://example.com/ok"]
    assert imap.moved == ["2"]  # the failed message is left alone to retry next tick


def test_forged_display_name_sender_is_not_captured_or_touched():
    forged = _mail("r.hebsgaard@gmail.com <x@evil.io>", "pwn", "http://192.168.1.1/reboot")
    repo, imap, created = _poll([forged])
    assert repo.rows == [] and created == []
    assert imap.seen == [] and imap.moved == [] and imap.deleted == []


def test_database_is_committed_before_mail_is_moved_on_the_server():
    repo, imap, created = _poll([_mail("rhb@kmd.dk", "n", "https://example.com/a")])
    assert created and repo.log_at_commit == []  # nothing had changed on the server yet
    assert imap.moved == ["1"]


def test_failure_while_marking_mail_keeps_the_committed_captures():
    imap = FakeImap([_mail("rhb@kmd.dk", "n", "https://example.com/a")], fail_expunge=True)
    repo, _imap, created = _poll([], imap=imap)
    assert [r.url for r in repo.rows] == ["https://example.com/a"]
    assert len(created) == 1 and repo.commits == 1 and repo.rollbacks == 0


def test_copy_refused_never_deletes_the_mail():
    imap = FakeImap([_mail("rhb@kmd.dk", "n", "https://example.com/a")], copy_ok=False)
    _repo, imap, _created = _poll([], imap=imap)
    assert imap.deleted == [] and imap.expunged == []
    assert imap.seen == ["1"]  # marked read so it is not fetched again every tick


def test_expunge_only_removes_the_messages_this_run_handled():
    msgs = [_mail("rhb@kmd.dk", "a", "https://example.com/a"), _mail("x@evil.io", "b", "c")]
    _repo, imap, _created = _poll(msgs)
    assert imap.expunged == ["1"]


def test_connection_uses_a_timeout(monkeypatch):
    seen = {}

    def fake_ssl(host, port, **kwargs):
        seen.update(host=host, port=port, **kwargs)
        raise OSError("stop")

    monkeypatch.setattr(imaplib, "IMAP4_SSL", fake_ssl)
    with contextlib.suppress(OSError):
        poll_mailbox(FakeRepo(), _settings(), FixedClock(NOW))
    assert seen["host"] == "imap.example.com" and 0 < seen["timeout"] <= 60


# --- the job wrapper -----------------------------------------------------------------------


def _job(monkeypatch, imap, repo=None):
    import homeserver.mail_capture_job as mod

    repo = repo or FakeRepo(imap)
    reindexed = []
    monkeypatch.setattr(mod, "reindex", lambda r, sources, tz: reindexed.append(sources))
    archived = []

    async def archiver(cid, url):
        archived.append((cid, url))

    @contextlib.contextmanager
    def open_repo():
        yield repo

    job = mod.make_mail_capture_job(_settings(), open_repo, FixedClock(NOW), archiver, lambda: imap)
    return job, repo, reindexed, archived


async def test_job_records_a_run_reindexes_and_archives_only_links(monkeypatch):
    imap = FakeImap(
        [_mail("rhb@kmd.dk", "a", "https://example.com/a"), _mail("rhb@kmd.dk", "note only", "")]
    )
    job, repo, reindexed, archived = _job(monkeypatch, imap)
    await job()
    assert repo.runs == [("mail_capture", True, 2, None)]
    assert reindexed == [["capture"]]
    assert archived == [(1, "https://example.com/a")]


async def test_job_does_not_reindex_when_nothing_arrived(monkeypatch):
    job, repo, reindexed, archived = _job(monkeypatch, FakeImap([]))
    await job()
    assert reindexed == [] and archived == []
    assert repo.runs == [("mail_capture", True, 0, None)]


async def test_job_failure_rolls_back_and_records_only_the_error_type(monkeypatch, caplog):
    job, repo, _reindexed, archived = _job(monkeypatch, FakeImap([], fail_login=True))
    await job()
    assert repo.rollbacks == 1 and archived == []
    assert repo.runs == [("mail_capture", False, 0, "error")]
    assert "s3cret-pw" not in caplog.text and "LOGIN failed" not in caplog.text


def test_mail_already_read_in_the_inbox_is_still_captured():
    _repo, imap, created = _poll([_mail("rhb@kmd.dk", "n", "https://example.com/read")])
    assert len(created) == 1
    assert imap.searches and all(criteria == "ALL" for criteria in imap.searches)


def test_allowed_mail_in_junk_is_captured_and_moved_to_done():
    imap = FakeImap([], junk=[_mail("rhb@kmd.dk", "j", "https://example.com/junk")])
    repo, imap, _created = _poll([], imap=imap)
    assert [r.url for r in repo.rows] == ["https://example.com/junk"]
    assert imap.moved == ["101"] and imap.expunged == ["101"]


def test_non_allowed_mail_never_has_its_body_downloaded():
    imap = FakeImap(
        [_mail("evil@example.org", "spam", "https://evil.example")],
        junk=[_mail("evil@example.org", "spam2", "x")],
    )
    repo, imap, _created = _poll([], imap=imap)
    assert imap.fetches  # headers were looked at
    assert all("HEADER" in spec for _uid, spec in imap.fetches)
    assert repo.rows == []


def test_missing_junk_folder_is_skipped_without_error():
    imap = FakeImap([_mail("rhb@kmd.dk", "n", "https://example.com/a")])
    del imap.boxes["Junk"]
    _repo, _imap, created = _poll([], imap=imap)
    assert len(created) == 1
