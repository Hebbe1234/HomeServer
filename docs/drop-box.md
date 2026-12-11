# Drop box: sharing links and notes to the hub

`POST /capture` stores a link or a note in the hub so you can triage it later (Triage page,
search). This page shows how to send things to it from a phone.

The request:

```http
POST /capture HTTP/1.1
Host: <hub>:8000
Authorization: Bearer <token>
Content-Type: application/json

{"url": "https://example.com/article", "text": "optional note", "app": "Safari"}
```

- `url` (http or https) and/or `text` (up to 10 000 characters); at least one is needed.
- `app` (optional, up to 64 characters) says where it came from.
- `201` with the stored item; `200` with the existing item when the same URL was captured in the
  last 24 hours; `422` for an empty body or a bad address; `429` after 30 requests a minute.

The token needs the `write:additive` scope. Mint one on the server (the secret is shown once):

```sh
cd /opt/homeserver && docker compose exec app homeserver token create phone-share --scope write:additive
```

## iOS: a Shortcut in the share sheet

iOS Safari does not support the Web Share Target API (WebKit bug 194593), so an installed web
app never appears in the iOS share sheet. Use a Shortcut instead.

1. Open Shortcuts, tap **+** to make a new shortcut and name it "Send to hub".
2. Open the shortcut's settings (the **i** button) and turn on **Show in Share Sheet**. Under
   **Share Sheet Types** keep **URLs** and **Text** (turn the rest off).
3. Add the action **Get contents of URL** and fill it in:
   - URL: `http://<hub>:8000/capture` (use the Tailscale or HTTPS address when away from home).
   - Tap **Show more**. Method: **POST**.
   - Headers: add `Authorization` with the value `Bearer <token>`.
   - Request Body: **JSON**. Add a Text field `url` and set its value to the variable
     **Shortcut Input**. Add a Text field `app` with the value `iOS Shortcut`.
4. Optionally add **Show notification** with the variable **Contents of URL** to see the result.

The equivalent request, for testing from a terminal:

```sh
curl -X POST http://<hub>:8000/capture \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/article", "app": "iOS Shortcut"}'
```

To share plain text (a note rather than a page), make a second shortcut that sends the field
`text` instead of `url`: the hub rejects a `url` that is not an http or https address.

## Android: install the web app and share to it

On Android Chrome the installed web app is a share target.

1. Open the hub in Chrome and sign in (needs an address with HTTPS or a trusted origin that
   Chrome allows installing from, such as the Tailscale or HTTPS address).
2. Menu, **Install app** (or **Add to Home screen**, then **Install**).
3. In any app, tap **Share** and pick **HomeServer**. The page title, text and address are posted
   to the hub and the app opens at the Day screen.

How it works: the web manifest (`web/public/manifest.webmanifest`) declares

```json
"share_target": {
  "action": "/share",
  "method": "POST",
  "enctype": "application/x-www-form-urlencoded",
  "params": { "title": "title", "text": "text", "url": "url" }
}
```

The system submits that form to `POST /share` with your signed-in session cookie (there is no
service worker). The hub turns the form into a capture: `url` if it is an address, otherwise the
first address found in `text` (Android Chrome often puts the page address in `text`), and the
title and remaining text become the note. The item is stored with `app` set to `share`, and the
response is a redirect to `/`. An empty or unusable share is silently ignored.

`/share` is exempt from the `X-Requested-With` check that other session writes need, because the
share sheet cannot add headers; the `SameSite=Lax` cookie keeps other sites from posting to it.
It needs the same `write:additive` access as `/capture` and can only add captures.

Share target only works for the installed app, not for a plain browser tab.

## Mail: send things to the hub by email

For phones where neither the Shortcut nor the share target works. The hub polls a dedicated IMAP
mailbox every 5 minutes (`HOMESERVER_MAIL_CAPTURE_ENABLED=true`). It is off by default and does
nothing until the host, user, password and sender list are all set.

```sh
HOMESERVER_MAIL_CAPTURE_ENABLED=true
HOMESERVER_MAIL_IMAP_HOST=imap.mail.me.com   # iCloud; any IMAP provider works
HOMESERVER_MAIL_IMAP_USER=<the mailbox address>
HOMESERVER_MAIL_ALLOWED_SENDERS=you@example.com,you@work.example   # comma separated
sudo bash /opt/homeserver/deploy/set-secret.sh HOMESERVER_MAIL_IMAP_PASSWORD   # an app-specific password
```

- Everything in the inbox and in the Junk folder counts as unprocessed, read or not (a new
  mailbox's first mails often land in Junk). Only mail whose From address is in the sender list is
  read; for any other mail only the headers are ever downloaded.
- Only mail whose From address is in the sender list is read. Everything else stays unread and is
  never stored or answered.
- The first web address in the mail becomes a link capture (archived like any link); the subject
  and the rest of the text become the note. A mail with only a subject is a note. HTML-only mail is
  reduced to its text and links. Attachments are ignored.
- Handled mail is marked read and moved to the `Done` folder (created if missing); mail is only
  deleted from the inbox after the copy succeeded. The same link within 24 hours is not captured
  twice. A wrong password is retried every 5 minutes, so fix it quickly: some providers lock the
  account after repeated failures.
- The sender check reads the From address only. A mail whose From header the parser had to repair,
  or that lists several addresses, is ignored. A forged but well-formed From address is only as
  safe as the provider's spam and DMARC filtering, so keep the mailbox address private.
- Every run is logged as `mail_capture` in the run log (the Completeness panels on the Hub data dashboard show it); the panel "Mail capture: items per
  week" counts them without any content.

## Weekly review and the Hub data panel
The weekly review has a "From your inbox" section (`inbox` and `inbox_total` in `GET /weekly-review`):
the oldest five items still unprocessed after more than a day, and how many there are. It is absent
when nothing qualifies. The Hub data dashboard has "Drop box: captures per week" (by status), read
from the `grafana_capture` view, which never exposes the text, URL or app of a capture.

