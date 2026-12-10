# Pocket check: what to take with you

The Day screen shows a "Take with you" card shortly before you usually leave the house. Each line
is one thing to carry, with the reason underneath ("Return Dune - due today", "Umbrella - rain
likely at 17:00").

## When it shows

The card appears from `show_from` until `leave_by` (both from `GET /pocket`) and only when the list
is not empty. `leave_by` is the median weekday departure of the last 30 days from presence
(fallback 08:00); `show_from` is 45 minutes before it. Outside that window, on other days than
today and on the guest face the card is hidden (errand tasks and gift ideas are private).

## What feeds it

| Item kind | Source | Rule |
|-----------|--------|------|
| return | library loans | books due within 3 days or overdue |
| weather | stored hourly forecast | umbrella or jacket for the hour you are back |
| gift | birthdays and gift ideas | today's birthdays |
| errand | Todoist | open tasks with the label `POCKET_ERRAND_LABEL` |
| always | settings | the `POCKET_ALWAYS` list |

The return time used for the weather is the end of the last timed calendar event today, else the
usual weekday away interval from presence, else 17:00. A source without data adds nothing.

## Settings

- `POCKET_ALWAYS`: comma separated things you always carry, e.g. `keys,wallet,phone`. Default empty.
- `POCKET_ERRAND_LABEL`: the Todoist label that marks an errand. Default `errand`.

The same list is available as `GET /pocket` and the MCP tool `get_pocket`.

## Open the card from an NFC sticker or a QR code

The card lives on the Day screen, so a tag only has to open the hub address. Put a sticker by the
door and tap it on the way out.

iOS (the same Shortcuts recipe as in [drop-box.md](drop-box.md)):

1. Open Shortcuts, tap **+** and name it "Pocket check".
2. Add the action **Open URLs** and enter `http://<hub>:8000/` (the Tailscale or HTTPS address
   works away from home).
3. Open the **Automation** tab, tap **+**, choose **NFC**, scan the sticker and name it. Pick
   **Run Shortcut** and select "Pocket check". Turn off **Ask Before Running**.
4. Optional, to read it without leaving the Shortcuts app: add **Get contents of URL** for
   `http://<hub>:8000/pocket` (header `Authorization: Bearer <token>` when sign-in is on) and
   **Show result** instead of **Open URLs**.

QR code: make a QR code of the hub address (any generator, or the share sheet's **QR code**
option in Safari) and stick it where you leave. Scanning with the camera opens the Day screen.

Android: write the hub address to the NFC tag with an app such as NFC Tools (record type URL), or
print the QR code; tapping or scanning opens the Day screen in Chrome.
