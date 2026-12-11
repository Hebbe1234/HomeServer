# Mail capture Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mail from allow-listed senders to a dedicated IMAP mailbox becomes captures in the hub Inbox.

**Architecture:** A pure mapper turns a mail into a `CaptureIn` by reusing `share_to_capture`; an IMAP job (stdlib `imaplib` + `email`, run in a thread) polls UNSEEN mail every 5 minutes, stores captures via the existing `Repository.add_capture`, archives links with `app.state.capture_archiver`, then moves handled mail to `Done`. Off by default.

**Tech Stack:** Python 3.15, FastAPI app factory in `main.py`, pytest, Postgres, Grafana JSON dashboards.

**Spec:** `docs/superpowers/specs/2026-12-11-mail-capture-design.md`

## Global Constraints

- Settings use the `HOMESERVER_` prefix; secrets are read via `deploy/set-secret.sh`, never logged; `mail_imap_password` is added to the same secret-field validator list as `router_password` in `core/config.py`.
- `mail_capture_enabled` defaults to false; with it false or any of host/user/password/allowed_senders unset the job does nothing and never connects.
- Only the `From` address is compared (case-insensitive) against `mail_allowed_senders` (comma list). Other mail stays unread and untouched; its content is never stored or logged.
- Capture `app` value is `mail`. Text capped at `MAX_TEXT` (10 000), duplicate-link window is the existing 24 h rule.
- Owner rules: a new source also gets a panel on the Hub data dashboard (and the Grafana view whitelist), a wiki page, and a `docs/drop-box.md` section. No GitHub Actions; run only the relevant tests locally.

## Review Focus

- Look-alike sender (`r.hebsgaard@gmail.com.evil.io`, display name containing an allowed address): rejected.
- HTML-only mail: link and text still captured from the stripped text.
- Mail with no link and empty body but a subject: captured as a note from the subject.
- Mail with neither subject nor body, or only an unsubscribe footer: skipped and marked seen, not an error.
- IMAP login failure or dropped connection mid-run: logged without credentials or message content, next tick retries, no mail lost or duplicated.

---

### Task 1: Mapper and sender check

**Files:**
- Create: `src/homeserver/mail_capture.py`
- Test: `tests/unit/test_mail_capture.py`

**Interfaces:**
- Produces: `def sender_allowed(from_header: str, allowed: list[str]) -> bool`; `def mail_to_capture(subject: str, body: str) -> CaptureIn | None` (None when there is nothing to capture); `def message_parts(raw: bytes) -> tuple[str, str, str]` returning (from_address, subject, plain_text_body).
- Consumes: `share_to_capture(*, title, text, url) -> CaptureIn` from `homeserver.api.capture`.

- [ ] **Step 1: Write failing tests** in `tests/unit/test_mail_capture.py`: `test_sender_allowed_matches_case_insensitive_address`, `test_sender_allowed_rejects_lookalike_domain` (`r.hebsgaard@gmail.com.evil.io`), `test_sender_allowed_uses_address_not_display_name` (`"r.hebsgaard@gmail.com" <x@evil.io>` is rejected), `test_mail_to_capture_link_in_body` (link + note, `app == "mail"`), `test_mail_to_capture_subject_only_is_note`, `test_mail_to_capture_empty_returns_none`, `test_message_parts_prefers_plain_text_and_strips_html_only_mail`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/test_mail_capture.py -q`; expected FAIL (module missing).
- [ ] **Step 3: Implement** the three functions in `src/homeserver/mail_capture.py` using `email.message_from_bytes` with `policy.default`, `email.utils.parseaddr` for the address, and a small tag-stripper (`html.parser`) for HTML-only mail; `mail_to_capture` calls `share_to_capture(title=subject, text=body, url="")` and returns None when both text and url are empty; set `app` to `"mail"` via `model_copy(update=...)`.
- [ ] **Step 4: Run** the same command; expected all PASS.
- [ ] **Step 5: Commit** `feat: mail to capture mapper and sender check`.

### Task 2: Settings and polling job

**Files:**
- Modify: `src/homeserver/core/config.py` (near `retyped_enabled`, and the secret validator list)
- Modify: `src/homeserver/main.py` (job list near `retyped`, around line 893)
- Create: `src/homeserver/mail_capture_job.py`
- Test: `tests/unit/test_mail_capture_job.py`

**Interfaces:**
- Consumes: Task 1 functions; `Repository.add_capture`, `find_recent_capture_by_url`, `reindex`, `app.state.capture_archiver`.
- Produces: settings `mail_capture_enabled: bool = False`, `mail_imap_host: str | None`, `mail_imap_port: int = 993`, `mail_imap_user: str | None`, `mail_imap_password: str | None`, `mail_allowed_senders: str = ""` with property `mail_allowed_sender_list: list[str]`; `def poll_mailbox(repo: Repository, settings: Settings, clock: Clock, imap_factory: Callable[[], IMAP4]) -> list[int]` returning new capture ids; `def make_mail_capture_job(settings, open_repo, clock, archiver) -> Callable[[], Awaitable[None]]`, registered every 5 minutes.

- [ ] **Step 1: Write failing tests** with a fake IMAP class (methods `login`, `select`, `search`, `fetch`, `store`, `copy`, `expunge`, `logout`): `test_disabled_or_unconfigured_never_connects`, `test_allowed_mail_captured_and_moved_to_done`, `test_unknown_sender_left_unread_and_untouched`, `test_duplicate_link_within_24h_not_captured_twice`, `test_empty_mail_marked_seen_not_captured`, `test_login_failure_logs_without_credentials` (assert password absent from `caplog`), `test_one_bad_message_does_not_stop_others`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/test_mail_capture_job.py -q`; expected FAIL.
- [ ] **Step 3: Implement** settings, `poll_mailbox` (search UNSEEN, fetch `RFC822`, per-message try/except, create `Done` if missing, mark `\Seen`, copy to `Done`, delete from inbox, expunge) and the job wrapper (no-op unless enabled; `asyncio.to_thread`; after commit, schedule `archiver(id, url)` for link captures; record the run outcome with the same `Repository.add_run` used by sources so `source_status` shows it). Register in `main.py` like `retyped`.
- [ ] **Step 4: Run** the same command plus `uv run pytest tests/unit/test_mail_capture.py tests/integration/test_capture_api.py -q`; expected PASS.
- [ ] **Step 5: Commit** `feat: poll an IMAP mailbox into captures`.

### Task 3: Dashboard panel, docs, secret wiring

**Files:**
- Modify: the migration or view definition that creates `grafana_capture` (add a new Alembic migration; do not edit an old one) to expose `app = 'mail' AS via_mail`; `grafana/dashboards/hub-data.json`; `docs/drop-box.md`; `deploy/set-secret.sh` usage notes; `.env.example`
- Test: existing Grafana view/dashboard tests, plus one asserting the view still has no text/url/app columns

**Interfaces:** Consumes the `capture` table; produces view column `via_mail boolean`.

- [ ] **Step 1: Write a failing test** that `grafana_capture` has a boolean `via_mail` and still no `text`, `url` or `app` column.
- [ ] **Step 2: Run** it (find the existing view test with `grep -rn grafana_capture tests`); expected FAIL.
- [ ] **Step 3: Add the migration and the panel** "Mail capture: items per week" (same query shape as the existing capture panel, `WHERE via_mail`). Add the Mail section to `docs/drop-box.md` and the env keys to `.env.example`.
- [ ] **Step 4: Run** the relevant view and dashboard tests; expected PASS.
- [ ] **Step 5: Commit** `feat: mail capture panel and docs`.
