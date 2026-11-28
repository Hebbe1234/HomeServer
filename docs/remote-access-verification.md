# Remote access: external verification checklist

Part of epic #484, issue #549. Run it **after** the hub is reachable from outside the LAN (Tailscale first,
public exposure later) and after every change to the auth layer. Fill in the results table at the bottom and commit it.

Names: `HUB` = the address you test (`https://homeserver.<tailnet>.ts.net` or the public name). `TOKEN` = a
**read** machine token made for this test (`homeserver token create verify --scope read`; revoke it at the end).
Run the "from outside" steps from a phone on mobile data or a laptop that is not on the home Wi-Fi.

## 1. Nothing but the intended endpoint answers (from outside)

| # | Test | Expected |
|---|---|---|
| 1.1 | `nmap -Pn -p 22,80,443,3000,5432,8000 <public IP or tailnet name>` | Only the intended port (443 via Tailscale/Caddy) is open. 3000 (Grafana), 5432 (Postgres) and 8000 (app) are closed. Never forward them. |
| 1.2 | `curl -i $HUB/health` | `200`, no detail beyond status. |
| 1.3 | `curl -i $HUB/today`, `/weather/current`, `/budget`, `/network/devices`, `/sources` (no token) | `401` with `WWW-Authenticate: Bearer` and a JSON `detail`, never data. |
| 1.4 | `curl -i -X POST $HUB/checkin -d '{}'` and `-X DELETE $HUB/goals/1` (no token) | `401`. |
| 1.5 | `curl -i $HUB/mcp` and a JSON-RPC `tools/list` POST (no token) | `401`. |
| 1.6 | `curl -i $HUB/oauth/google/start` from outside | Not reachable (`401`/`403`/`404`), the Google consent flow is LAN only. |
| 1.7 | `curl -i -H 'X-Forwarded-For: 10.0.0.60' $HUB/today` | `401`. A spoofed forwarded address never grants LAN trust. |
| 1.8 | `curl -i -H 'Host: evil.example' $HUB/health` | `400` (allowed hosts). |
| 1.9 | Open `$HUB/` in a private browser window | Sign-in screen, no tiles with data. |

## 2. Tokens and scopes

| # | Test | Expected |
|---|---|---|
| 2.1 | `curl -H "Authorization: Bearer $TOKEN" $HUB/today` | `200`. |
| 2.2 | Same token on `POST /checkin` | `403` (read token cannot write). |
| 2.3 | `curl "$HUB/today?token=$TOKEN"` | `401` (tokens are never accepted in the URL). |
| 2.4 | `homeserver token revoke verify`, then repeat 2.1 | `401` on the very next request. |
| 2.5 | A token past its expiry | `401`. |

## 3. Sign-in, sessions, lockout

| # | Test | Expected |
|---|---|---|
| 3.1 | Sign in with the owner Google account (passkey/MFA prompt appears) | Web app loads. |
| 3.2 | Sign in with any other Google account | Refused, `login_failed` event appears on the panel. |
| 3.3 | After signing in, `POST` without the `X-Requested-With: homeserver` header | `403`. |
| 3.4 | "Sign out", then reload | Sign-in screen. "Sign out everywhere" ends all sessions. |
| 3.5 | 10 bad tokens or bad callbacks within 5 minutes from one client | `429` with `Retry-After`, `rate_limited` event, lockout clears after 15 minutes. |

## 4. Headers and TLS

| # | Test | Expected |
|---|---|---|
| 4.1 | `curl -sI $HUB/health` | `Strict-Transport-Security` (HTTPS only), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`. |
| 4.2 | `curl -sI $HUB/today -H "Authorization: Bearer $TOKEN"` | `Cache-Control: no-store`. |
| 4.3 | `curl -sI -H 'Origin: https://evil.example' $HUB/health` | No `Access-Control-Allow-Origin` header. |
| 4.4 | `openssl s_client -connect <host>:443 -servername <host>` or SSL Labs for a public name | Valid certificate, TLS 1.2+ only. |

## 5. Logs and monitoring

| # | Test | Expected |
|---|---|---|
| 5.1 | `docker compose logs app \| grep -E 'hs_|Bearer|Cookie'` after the tests above | No output. Logs never contain tokens, cookies or request bodies. |
| 5.2 | Grafana, Hub data dashboard, "Auth:" panels | The denied requests from section 1 show in "denied requests per hour" and "access by origin" (client = your phone's address or the Tailscale/proxy address; `proxied` is true behind a proxy). |
| 5.3 | Make 5 bad attempts within 10 minutes | "Auth: failures in the last 10 minutes" turns red. |
| 5.4 | Machine token panel | `last used` of the test token is set; the revoked token shows `revoked`. |

The failure counter is the "visible warning" for repeated failures: look at the dashboard after exposing the hub
and after any trip. There is no push alert yet.

## Results (fill in after exposure)

| Date | Tester | Front (Tailscale / public) | Sections passed | Failures and follow-up issues |
|---|---|---|---|---|
| | | | | |
