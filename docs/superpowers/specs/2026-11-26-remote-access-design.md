# Remote access to the hub: threat model, options and recommended design

Date: 2026-11-26. Issue: #544, part of epic #484. Status: **proposal, awaiting owner approval (#545)**. Docs only: no code, no network change.

## Hard rule

**Nothing is exposed before auth is built and approved.** No port is opened, no router or firewall rule changed, no DNS record created and no tunnel started until (1) the owner has approved this design, (2) authentication and authorization are built and tested on the LAN, and (3) the owner performs the exposure step (#548) by hand. Every child issue below stays inside that order.

## 1. Where we are today (from the code)

- **No authentication anywhere.** `main.py` builds one FastAPI app with about 30 routers (weather, prices, commute, tasks, budget, goals, check-ins, library, network, sources, server health, ...), the `/oauth/google` consent flow, the MCP app mounted at `/mcp` and the web app as a last catch-all (`mount_web`). Nothing checks who the caller is.
- The only guards are `TrustedHostMiddleware` (`HOMESERVER_ALLOWED_HOSTS`) and the MCP DNS-rebinding settings in `mcp/server.py`. Both are Host-header checks that any non-browser client can satisfy. They are not authentication.
- **Network**: `compose.yaml` publishes the app on `${HOMESERVER_HOST:-127.0.0.1}:${HOMESERVER_PORT:-8000}`, i.e. bound to the LAN IP (or loopback), never 0.0.0.0. Postgres has no published port. The optional `compose.https.yaml` adds Caddy on the same LAN IP (80/443) with a Let's Encrypt certificate through the Cloudflare DNS challenge, so a real hostname and DNS API token already exist. Grafana (observability stack) is published on the same host, port 3000, and Loki/Promtail are internal.
- **Writes exist**: REST `POST /tasks/{id}/complete`, `/people`, `/people/{id}/gifts`, `/checkin`, `/goals`, `/goals/{id}/entries`, `PATCH /network/devices/{mac}`, and three `DELETE` routes. MCP has read-only tools (annotated `READ_ONLY`) and a few additive-write tools (`add_birthday`, `add_gift_idea`, `add_goal`, `add_goal_entry`, annotated `ADDITIVE_WRITE`).
- **Secrets**: provider credentials (YNAB, Todoist, Garmin, Google refresh token, Cloudflare DNS token, ...) live in `/opt/homeserver/.env` and in the database (`oauth` token rows). They are written with `deploy/set-secret.sh` (no echo, never in argv, `--list` shows names only, `--unset` removes keys).
- The only OAuth code is the Google Calendar **client** (`api/oauth_google.py`). The hub has no concept of its own user, session or token.

## 2. Threat model

### Assets
Calendar, tasks, budget (YNAB), library, commute and weather (implies home/work location), Garmin activity and sleep, network device inventory, mood check-ins, gift ideas and birthdays. Behind the hub, the stored third-party credentials and the ability to act as the owner (complete tasks, write check-ins). A compromised hub host also exposes `.env`.

### Attackers
| Attacker | Goal | Relevant when |
|---|---|---|
| Internet scanner / bot | Find an open service, brute force or exploit it | Anything is published |
| Targeted attacker who learns the hostname (certificate transparency logs publish every public certificate name) | Read personal data, pivot to the host | Public hostname exists |
| Anyone on the same Wi-Fi as a phone or laptop away from home | Sniff or tamper with traffic | Plain HTTP or bad TLS |
| Someone who finds or steals a device | Use a logged-in browser or a stored token | Lost phone or laptop |
| Leaked token (git, chat, log, screenshot, shell history) | Replay it from anywhere | Any bearer token |
| Malicious web page in the owner's browser | CSRF or cross-origin reads against a cookie session | Cookie sessions exist |
| Compromised third party in the path (tunnel vendor, identity provider) | See or alter traffic, impersonate | Options 2 and 3 |
| Compromised LAN device (IoT, guest) | Reach the unauthenticated LAN API today | Already true now |

### Scenarios and the required answer
- **Lost device**: the owner can revoke that one device (its session or token) in one action, without re-keying others. Sessions are short, tokens are per device, the identity provider account has MFA.
- **Leaked token, read vs write**: a leaked read token shows data but cannot change it; a leaked write token can complete tasks, add check-ins and delete rows (the destructive routes). Therefore tokens carry scopes (section 6), write scope is never the default, and no token can reach secrets or the database directly (the hub exposes no endpoint that returns credentials; keep it that way and cover it with a test).
- **What MCP can reach**: every MCP tool, so an MCP token is as powerful as its scope. Read tools return personal data, write tools are additive only. A prompt-injected MCP client (text in a calendar entry or web page steering the model) can call any tool its token allows, so the machine token for claude.ai is read-only plus, at most, the additive writes, and never the destructive routes.
- **Brute force / credential stuffing**: removed by not having passwords in the hub at all (identity provider with MFA), plus rate limiting and lockout on whatever endpoint remains.
- **Exploit of the app itself** (parser bug, SSRF, dependency CVE): the reason authentication must happen before the request reaches application code and why the hub should not be the only line of defence.
- **LAN attacker today**: out of scope for remote access, but the same default-deny work closes it if LAN auth is enabled later (section 8).

### Out of scope
Nation-state or physical access to the server, compromise of the owner's Google/GitHub account without MFA bypass, denial of service.

## 3. Approaches compared

| | 1. Tailscale (WireGuard) | 2. Public HTTPS + identity-aware proxy | 3. Auth inside the hub (OAuth 2.1 / OIDC) |
|---|---|---|---|
| Exposure | Nothing public; devices join a private network | Public hostname, only the proxy is exposed | Public hostname, the hub itself is exposed |
| Who authenticates | Device key plus the Tailscale identity login (MFA via the identity provider) | Proxy (Cloudflare Access, or oauth2-proxy/Authelia) using Google/GitHub, one-account allow-list, MFA | The hub: validates tokens or is its own authorization server |
| Code to write | Almost none (install client, ACL) | Small: forward-auth config, trust the proxy header, JWT check | Most: token validation, consent, PKCE, refresh, revocation, metadata endpoints |
| Risk of getting it wrong | Low | Medium (proxy misconfig, header spoofing if the app port is reachable) | Highest (hand-written auth) |
| Cost | Free personal tier (up to 3 users, 100 devices at time of writing; verify) | Cloudflare Tunnel and Access free tier (up to 50 users; verify) or self-hosted proxy free; domain about a few EUR per month (already owned for Caddy) | Free, plus a library such as Authlib or an existing authorization server |
| Third party in the path | Tailscale coordination server (traffic is end-to-end WireGuard, relays see only ciphertext) | Cloudflare terminates TLS and sees all plaintext traffic (Tunnel); with a self-hosted proxy plus port forward there is no such party but the home IP is public | Only the identity provider at login time; with port forward no party sees traffic |
| Phone and laptop | Needs the Tailscale app on each device, always-on VPN | Works from any browser, no app | Works from any browser |
| Claude Code / Desktop (MCP) | Works if the machine is on the tailnet | Works with a service token (Cloudflare Access service tokens) or a Bearer header | Works with Bearer or OAuth |
| **claude.ai remote MCP** | **No**: Anthropic's cloud cannot join the tailnet (Tailscale Funnel would publish a public endpoint, which is option 2/3 in disguise) | **Only with care**: claude.ai connectors expect the MCP OAuth 2.1 flow (discovery metadata, dynamic client registration, PKCE). A proxy that does a browser redirect login does not satisfy that; Cloudflare's MCP-aware Access support or a bypass for `/mcp` backed by hub-side token checks would be needed | **Yes**: the only option that implements the standard flow claude.ai expects |
| Defence in depth | Add hub auth later | Add hub-side JWT validation | This is the hub-side layer |

### Recommendation: staged combination

Prefer well-reviewed components over hand-written auth, and add the expensive part only when it buys something.

1. **Stage A (the build): default-deny authentication in the hub, on the LAN, still not exposed.** The hub validates a signed token on every request (section 5). Tokens are issued by an existing component, not by hand-written crypto: the hub verifies OIDC ID/access tokens (JWTs signed by the identity provider, checked with a maintained library against the provider's JWKS) for humans, and it hashes and stores random machine tokens for MCP and scripts. This is needed under every option, because it is the layer that survives a misconfigured tunnel or proxy, and it is what the route-inventory test enforces.
2. **Stage B (first exposure, owner action): private network.** Tailscale (WireGuard) on the server, phone and laptop. Zero public surface, covers phone, laptop and Claude Code/Desktop (MCP over the tailnet). This is the first thing that leaves the LAN, because it is the smallest attack surface and the hub-side auth from stage A is already in place beneath it.
3. **Stage C (only if claude.ai remote MCP is wanted): publish `/mcp` and nothing else** through a public HTTPS endpoint (Cloudflare Tunnel, or the existing Caddy plus a port forward), protected by the hub's own MCP OAuth 2.1 flow with a read-only default scope. Everything else (web app, REST, Grafana, health detail) stays tailnet-only. This is a separate owner decision with its own review, since it is the one place the hub is genuinely on the internet.

Why not 2 for everything: it puts a US third party in front of all personal data and buys nothing Tailscale does not give for a single-user hub, apart from browser access without an app. Why not 3 as the only layer: most to get wrong, and not needed until claude.ai is in the picture. Why not 1 alone: it cannot serve claude.ai and leaves the LAN API open to anything already on the LAN.

## 4. Identity provider and MFA

- **Provider**: the owner's existing Google account (already linked for Calendar) via OIDC. GitHub is the alternative. No local passwords, no password reset, no sign-up. Alternative if the owner dislikes a big-tech login: self-hosted Authelia or Authentik, at the cost of running one more service to patch. Recommendation: Google.
- **Allow-list**: exactly one verified email / `sub` claim, set with `set-secret.sh` (`HOMESERVER_OWNER_SUB`). A second household member is added by extending the list to a set, not by redesign. The check uses the immutable `sub`, not the email.
- **MFA**: enforced at the provider (passkey or authenticator app on the Google account) and required by the owner as a precondition. The hub checks the `amr`/`acr` claim where the provider supplies it, and otherwise documents the dependency. For Tailscale the device login goes through the same account.
- **Machine tokens** bypass MFA by design and are therefore narrow (scope, lifetime, per-client, revocable).

## 5. Sessions, tokens, revocation

- **Browser (web app)**: OIDC authorization code with PKCE; the hub exchanges the code server-side and sets an httpOnly, Secure, SameSite=Lax session cookie holding an opaque random id (not a JWT), looked up in the database. Idle timeout 12 hours, absolute lifetime 14 days, sliding. No tokens in URLs, in `localStorage` or in logs.
- **Machine tokens (MCP, scripts, widgets)**: random 256-bit values shown once, stored only as a hash, one row per client with name, scope, created, last used, expiry (default 90 days, maximum 1 year). Sent as `Authorization: Bearer`. Never accepted in the query string.
- **OAuth 2.1 for claude.ai (stage C only)**: access tokens 15 to 60 minutes, rotating refresh tokens 30 days, PKCE required, dynamic client registration restricted to the allow-listed owner consent, protected-resource and authorization-server metadata endpoints as per the MCP authorization spec. Built on a maintained library (the MCP Python SDK already has auth support; evaluate it before writing anything).
- **Revocation**: a `revoked_at` on sessions and tokens, checked on every request (database lookup, cheap at this scale). A "sign out everywhere" and "revoke token X" action on a Settings page and a CLI. Revoking a lost phone revokes only its session or token.
- **Key rotation**: hub signing/cookie secret rotated with `set-secret.sh`; rotation invalidates all sessions, which is acceptable.

## 6. Authorization scopes

| Scope | Allows | Default for |
|---|---|---|
| `read` | All `GET` routes, MCP `READ_ONLY` tools | Any new token, claude.ai |
| `write:additive` | Additive writes: check-in, add birthday/gift/goal/entry, complete task | Web app session, owner-chosen machine tokens |
| `write:destructive` | `DELETE` routes, `PATCH /network/devices`, anything that removes or edits history | Web app session only; never a machine token unless the owner opts in |
| `admin` | Manage tokens and sessions, settings | Web session after a recent re-authentication |

Scopes are declared on each route (a dependency per router), so a new endpoint must pick one. MCP tools map by their existing annotation (`READ_ONLY`, `ADDITIVE_WRITE`).

## 7. Transport and request hygiene

- **HTTPS everywhere** outside the LAN: Tailscale gives WireGuard plus optional `tailscale cert`; the existing Caddy (`compose.https.yaml`) already terminates TLS with a Let's Encrypt DNS-challenge certificate.
- **HSTS** (`max-age` 1 year, no `preload` until stable), added by Caddy or middleware, only on HTTPS responses.
- **Cookies**: `Secure`, `HttpOnly`, `SameSite=Lax`, `__Host-` prefix.
- **CSRF**: with `SameSite=Lax` plus a required custom header (or double-submit token) on every state-changing cookie-authenticated request; bearer-token requests are not CSRF-prone and skip it.
- **CORS**: no wildcard. Allow only the hub's own origin (the web app is same-origin); no credentials for other origins.
- **Rate limiting and lockout**: per-IP and per-token limits on login, token and `/mcp` endpoints (for example 10 failures in 5 minutes gives a 15 minute lockout). Behind a proxy the real client IP comes only from a trusted forwarded header. Use a maintained limiter library, not custom code.
- **Security headers**: CSP for the web app, `X-Content-Type-Options`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on API responses.
- **Logging**: access logs record method, path template, status, client name and request id, never the `Authorization` header, cookies, query secrets, request bodies or note text. A test asserts that a request carrying a token produces no log line containing it.

## 8. LAN devices stay frictionless

Recommended: **trusted LAN allow, narrowly.** Requests from the LAN (source address in the LAN CIDR, seen directly and not via a forwarded header) are accepted as the `read` plus `write:additive` scope with no login, so the kitchen tablets behave exactly as today. This is opt-in per CIDR (`HOMESERVER_TRUSTED_NETWORKS`), off by default in tests, and **never applies to requests that arrive through the tunnel, Tailscale proxy or any `X-Forwarded-For`** (those must authenticate even if the forwarded address looks local). Destructive and admin scopes always need a real credential, even on the LAN.
Fallback if the owner does not trust the LAN (guest devices, IoT): long-lived per-device tokens (1 year) stored by the tablet, revocable individually, issued once through a QR/pairing page. Decision for the owner (section 14).

## 9. Network exposure

- **Ports**: stage B opens nothing inbound (Tailscale uses outbound connections and NAT traversal). Stage C, if chosen, needs only 443 to the proxy, never port 8000, 5432 or 3000. Postgres stays unpublished. Grafana stays on the LAN/tailnet only.
- **Firewall**: host firewall default deny inbound; allow 8000/443 from the LAN CIDR and the tailnet interface only.
- **Paths that stay private (never reachable from the internet)**: everything except `/mcp` in stage C; always private: `/oauth/google/*` (one-time consent flow, run from the LAN), `/health` detail and server-health pages, source admin and badge pages, Grafana, the database. A public front end allow-lists paths (`/mcp`, its OAuth endpoints), not deny-lists.
- **`HOMESERVER_ALLOWED_HOSTS`**: add the Tailscale MagicDNS name (stage B) or the public hostname (stage C) explicitly; no wildcards. `compose.https.yaml` already derives it from `HOMESERVER_PUBLIC_HOST`.
- **No direct route to the app**: the app port must not be reachable except through the intended front, otherwise a spoofed forwarded header bypasses a proxy.

## 10. Secrets handling

- New secrets (OIDC client id and secret, cookie/signing key, trusted networks, owner `sub`, Tailscale auth key if used) are set only with `deploy/set-secret.sh` (no echo, not in argv or history) and listed with `--list`. Retired ones are removed with `--unset`.
- Machine tokens are never stored in `.env`: hashed in the database, shown once at creation.
- Rotation: documented runbook per secret (OIDC client secret yearly or on suspicion, signing key on suspicion, machine tokens by expiry). Secrets never appear in git, logs, PR text or issue comments.
- A leaked-token drill is part of verification: revoke, confirm 401 within one request.

## 11. Monitoring

- Auth events (login success/failure, token created/revoked, rate-limit hit, scope denied, request from an unexpected network) are logged as structured lines without secrets and shipped by the existing Promtail to Loki.
- A Grafana panel on the Hub dashboard: failed logins and 401/403 per hour, active sessions and tokens, last use per machine token. Alerts: more than N failures in 10 minutes, a login from a new country/ASN, a token used after a long idle period, any request to a private path from outside the LAN.
- New agent or source rule: the panel and its `grafana_ro` view whitelist ship in the same child (#549).

## 12. Testing

- **Route-inventory test**: enumerate every route of the built app (including the `/mcp` mount and the web catch-all) and assert that an unauthenticated request returns 401/403 except an explicit, reviewed allow-list (`/health` liveness, static web assets, login callbacks). A new endpoint is closed by default; adding one to the allow-list is a visible diff.
- Per-scope tests (read token cannot write; additive cannot delete), expired and revoked token tests, CSRF and CORS tests, log-hygiene test, rate-limit test, trusted-LAN tests (including the forwarded-header case that must not be trusted).
- Everything runs locally per the repo rules (no GitHub Actions).

## 13. Proposed split of the build children

The epic already lists the children; this design refines their content.

| Issue | Content | Gate |
|---|---|---|
| #544 | This document | merged |
| #545 | Owner reviews and approves this design, answers section 14 | needs-human |
| #546 | Default-deny middleware, scope model, machine-token table and CLI (create, list, revoke), route-inventory test, trusted-LAN allow, no exposure | after #545 |
| #547 | OIDC sign-in and session cookie for the web app, MCP bearer auth, CSRF/CORS/headers, rate limiting, log hygiene, Settings page for sessions and tokens | after #546 |
| #548 | Owner: Tailscale install and ACL (stage B), firewall, allowed hosts, TLS, verification from mobile data; stage C only if chosen | needs-human, after #547 approved |
| #549 | Failed-login monitoring, Grafana panel, alerts, external verification checklist (scan from outside shows nothing but the intended endpoint) | after #548 |
| New, optional | Stage C: MCP OAuth 2.1 authorization endpoints for claude.ai and a public `/mcp`-only front | only if the owner opts in; own review and own needs-human exposure issue |

## 14. Decisions needed from the owner

1. Approve the staged plan: hub-side auth first (LAN only), then Tailscale, and claude.ai remote MCP later or never?
2. Do you want claude.ai (cloud) to reach the MCP server? If yes, accept stage C (a public `/mcp`, third party or home IP exposed) later; if no, stage C is dropped.
3. Identity provider: Google (recommended), GitHub, or self-hosted Authelia/Authentik? Confirm MFA (passkey) is on for that account.
4. Which single account is allowed (email, and I will pin its `sub`)? Any second household member in the next year?
5. LAN tablets: trusted LAN with a CIDR (recommended) or per-device tokens?
6. Machine tokens: OK that claude.ai/MCP tokens are read-only by default, with additive writes opt-in, and destructive writes only from the web session?
7. Session and token lifetimes as proposed (12 h idle, 14 days absolute, machine tokens 90 days)?
8. Cost and third parties: comfortable with Tailscale as coordination party, and (stage C only) with Cloudflare seeing `/mcp` traffic?
9. Who does the exposure step (#548) and when: confirm that no port, DNS record or router change happens before you approve the built and tested auth.

**Reminder: nothing is exposed before auth is built and approved.** This document changes no configuration; every exposure step is an owner action after approval.
