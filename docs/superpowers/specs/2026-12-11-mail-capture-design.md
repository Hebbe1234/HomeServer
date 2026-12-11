# Mail capture: send links and notes to the hub by email

## Intent
The owner has no iPhone and the Android share target did not work from Edge. Email is the one
sender every phone has. Mail sent to a dedicated mailbox becomes a capture, the same as a share.
Unblocks #886 (phone capture).

## Goals
- Mail from an allow-listed sender becomes a capture in the Inbox, searchable, links archived.
- No public exposure: the hub polls the mailbox over IMAP. No inbound port, no MX record.
- Provider neutral: host, port, user and password come from settings (first user: iCloud,
  `imap.mail.me.com:993`, app-specific password).

## Non-goals
- Running a mail server. Replying to mail. Attachments and photos (follow-up issue: needs a new
  capture kind, file storage and a size cap). HTML rendering (plain text part only).

## Anti-goals
- Reading or storing mail from anyone but the allow-list. Secrets in the repo, logs or chat.
  Any outbound call beyond the IMAP server.

## Approaches considered
1. **Poll an IMAP mailbox (chosen).** Nothing exposed; works with any provider; small.
2. Run SMTP on the box (Postfix/aiosmtpd): needs port 25 open, an MX record, a domain and spam
   handling; most home ISPs block 25; conflicts with the Tailscale-first access decisions.
3. Forward mail through a webhook service: puts the owner's mail through a third party.

## Design
- Settings (env prefix HOMESERVER_): `mail_capture_enabled` (default false), `mail_imap_host`,
  `mail_imap_port` (993), `mail_imap_user`, `mail_imap_password` (secret, via set-secret.sh),
  `mail_allowed_senders` (comma list, compared case-insensitively to the From address).
- `homeserver/mail_capture.py`: pure `mail_to_capture(subject, body)` that reuses
  `share_to_capture` (first http(s) link in the text, subject and rest as note, app `mail`).
  The plain-text part is used; HTML-only mail is stripped to text; body capped at MAX_TEXT.
- A job (every 5 minutes, no-op unless enabled and configured): connect with imaplib over SSL,
  select INBOX and Junk, search ALL (handled mail moves to Done, so read mail is still unprocessed), fetch headers first, for each message check the From address against the allow-list,
  skip duplicates by URL within 24 h (existing rule), add the capture, reindex, archive links,
  then mark seen and move to a `Done` folder. Mail from other senders is left unread and
  untouched, never stored. One bad message never stops the others; failures log without
  message content.
- Logs each run in the run log (`source_run`: ok, items captured, error type only) and the Hub data
  dashboard gets a "Mail capture: items per week" panel from the existing `grafana_capture`
  view (a `mail` app filter). A wiki page documents setup. `docs/drop-box.md` gets a Mail section.

## Testing
TDD. Unit tests for `mail_to_capture` and the sender check (case, display names, spoofed
look-alikes). Job test against a fake IMAP object: allowed mail captured and moved, unknown
sender untouched, duplicate link not re-captured, connection error logged, disabled is a no-op.

## Left to the builder
Exact module names, the fake IMAP shape, the panel query, and the deploy/secret wiring.
