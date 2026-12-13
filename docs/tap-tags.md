# Tap tags (NFC stickers)

A cheap NFC sticker near the door, the bin or the bed lets you log something or acknowledge a nudge with one tap of the phone. The sticker holds a URL on the hub; opening it records the tap.

## What to buy
NTAG213 stickers (about 1-2 kr each; a pack of 10-20 is plenty). Prefer the plain paper or PVC kind, not the "on-metal" kind, unless the place is metal.

## Make a tag in the hub
1. Open the **Admin** page in the web app, section **Tap tags**, and add a tag: a label (for example "Door"), and an action:
   - `log` records that you tapped (leaving home, taking the bin out),
   - `ack` acknowledges a nudge key (the nudge stays quiet afterwards),
   - `timer` starts a timer of N minutes shown on the Day timeline.
2. The response shows the tag's path once, like `/tap/3?t=<token>`. The token is the credential: anyone with the URL can tap that tag. Copy it now; it is not shown again.
3. The full URL is the hub's address plus that path, for example `http://10.0.0.183:8000/tap/3?t=<token>` (use the Tailscale or LAN name you normally use on the phone).

## Write the sticker
Use any free NFC tools app (on iPhone "NFC Tools", on Android "NFC Tools" or "NXP TagWriter"): Write, Add a record, **URL/URI**, paste the full URL, hold the phone against the sticker. Optionally lock the sticker afterwards so nobody can rewrite it.

## Reading it
- iPhone XS and newer read NTAG stickers in the background: hold the top of the phone against it and tap the banner that appears. Older iPhones need an NFC reader app or a Shortcuts automation.
- Android reads them in the background when NFC is on and the screen is unlocked.
- The page that opens says what was recorded and has an **Undo** link; an undone tap does not count anywhere.

## First three places
Door (`log`, leaving/arriving), bin (`ack` of the bin nudge key, or `log`), bedside (`log` or a `timer`). Add more once these feel useful.

## Rotate a token
If a sticker is lost or the URL leaked: Admin, Tap tags, **Rotate** on that tag, then write the new URL to the sticker. The old URL stops working at once (404). Disable a tag the same way if you only want it paused.

## Grafana
The Hub data dashboard has "Taps: per tag and week" (view `grafana_tap_event`: tag id and time only; undone taps are left out; never labels or tokens). Tag ids match the ids in the admin list.
