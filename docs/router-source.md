# Router source spike (issue #412, for #33)

Router: i4882, firmware i4882-1.1.1, gateway `10.0.0.1`, `mini_httpd/1.30`, page title
"Administrative Console". Findings come from the **unauthenticated** side only: the login page,
its public script `scripts/ict_webui.js?ver=1853`, and one `req=ping` request. **No login was
attempted** and no credentials exist yet (#411). Everything marked *unverified* must be confirmed
on the first real run once #411 is done; the client (#413) must fail loudly when it does not match.

## Protocol (from the page's own script)

Single endpoint: `POST http://10.0.0.1/index.cgi` (plain http on the LAN; the https certificate is
not needed, never disable TLS verification globally). Bodies are form-style strings
`curpg=<page id>&curmenu=<uri>&req=<request name>&<params>&`.

1. **Session bootstrap (verified).** `POST index.cgi` with body `req=ping` and no headers returns
   `200`, a `Set-cookie: CGISID=<id>` header, an `X-CSRF-Token: <token>` header and a JSON status
   envelope (`timestamp, magic, mode, trlock, block, curpg, logged, changes, dbsync, authtype,
   idx_lang, ...`; `logged` is `"0"` before login).
2. **Every later request** carries the cookie `CGISID` plus the headers `X-CSRF-Token: <token from
   the previous response>` and `X-CSRF-Cookie: <CGISID value>`. The script refreshes the token from
   the `X-CSRF-Token` header of each response.
3. **Login (from script, unverified live).** `req=log_in` with form fields `username=<user>` and
   `password=<hash>` where the password is **not sent in clear**: the script sends the 32-bit
   unsigned hash `h = c + (h << 6) + (h << 16) - h` over the characters (an sdbm hash, see `aM` in
   the script), as a decimal number. Success answers `resp_t: "login_result"` with `status: "1"`;
   failure has another status.
4. **Connected devices (from script, unverified live).** `req=connected_devices_req` with
   `curpg` set to the id of the menu page `STATUS/CONNECTED_DEVICES`; the answer has
   `resp_t: "connected_devices_resp"` and `resp_body.connDevices[]` (bridges: `bridge_name`,
   `bridge_idx`, `devices[]` per port: `port`, `device_list[]` with `ipv4_addr`, `mac_addr`,
   `hostname`, `dhcp`). This is an internal JSON call, so no HTML parsing is needed. The exact
   `curpg` id is assigned by the menu at runtime: read it from the menu list in the login response
   (unverified) rather than hard-coding it.
5. **Logout.** `req=log_out`, answer `resp_t: "logout_ok"`. Always send it, also after errors
   (`req=session_kill` exists for a stuck session but is not used: it could lock the owner out).

There is **no online/offline flag**: the list holds the currently connected clients, so a device
is online when present and offline when it is absent; `dhcp` says whether the lease is dynamic.
There is no `first seen`: the hub keeps that itself. Vendor comes from the MAC prefix, offline.

## Rules for the client (#413)

- One login and one list request per run (every 5 minutes), logout in a `finally`.
- Single admin session: if the login answer reports an existing session or a forced logout (error
  codes `2301` session expired, `2309` credentials; others unknown), skip the run and leave the
  source stale rather than retry; never use `session_kill`.
- Fail loudly on a firmware change: if the envelope lacks `resp_t`/`resp_body`, `connDevices` is
  missing or a device lacks one of the four fields, raise an error naming the missing key and
  store nothing. Bump detection also on the script version in the login page (`ver=1853`).
- Credentials come from `HOMESERVER_ROUTER_USER` / `HOMESERVER_ROUTER_PASSWORD`; never log them,
  the hash or the CSRF token.

## Fixture

`tests/fixtures/router/connected_devices_resp.json` is synthetic (documentation IPs from RFC 5737,
locally administered MACs, invented hostnames). `tests/unit/test_router_fixture.py` checks its shape.
