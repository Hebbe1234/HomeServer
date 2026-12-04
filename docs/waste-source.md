# Waste pickup source: spike result (#915, epic #834)

Date: 2026-12-04. Municipality: Aalborg (code 0851). Only unauthenticated, polite requests with the hub's own User-Agent were made; nothing was evaded.

## Verdict: NO-GO for now (blocked on access, not on terms)

The schedule is not publicly readable without either a MitID login or an API key that was not issued to the hub. Building a client would mean using a credential we do not own. Per the scraping policy (never evade a login wall, only use what is openly offered), the source is **not built** until the owner picks one of the options below. `#916`-`#918` stay Todo and are marked blocked.

## What was found

| Route | Result |
|---|---|
| `https://aalborg.renoweb.dk/` and `/Legacy/JService.asmx` (RenoWeb Office) | 302 to `/Admin/Account/Login`. Login wall. Since May 2025 RenoWeb municipalities require MitID to see one's own pickup data (stated by the maintainers of the `affalddk` / `pyaffalddk` projects). |
| `https://servicesgh.renoweb.dk/v1_13/GetJSONRoad.aspx?municipalitycode=851&roadname=...` (the JSON API behind the RenoWeb mobile app, address lookup via road id, then `GetJSONAdress.aspx` and `GetJSONContainerList.aspx`) | Answers `200` with `{"status":{"id":2,"msg":"The apikey is empty."}}` (fixture: `tests/fixtures/waste/renoweb_servicesgh_no_apikey.json`). The community library works by shipping a key taken from the app. That key is not ours, so we do not use it. |
| `https://aalborgforsyning.dk/` (the utility's site) | Public pages, `robots.txt` only disallows `/bin/`, `/config/`, `/umbraco/`, `/views/`. The emptying-scheme page (`/services/vedligehold/toemningsordning/`) has no calendar feed, iCal link or open API. No separate terms-of-use page was found (`/vilkaar` and `/cookies` are 404; the privacy policy has nothing on automated access). |
| `pyaffalddk` municipality table | Lists Aalborg (0851) as `renoweb`; the README lists it under "Affaldsportal". The two disagree, so which backend serves Aalborg today could not be confirmed without a login. |

Terms verdict: no explicit prohibition found, but also no permission; the blocker is the access control, which is stronger than any terms question.

## Options for the owner (decision needed)

1. **Ask Aalborg Forsyning** for an official calendar feed (iCal) or an API key for personal use. Cleanest, probably slow.
2. **Owner exports the calendar** from the MitID-protected portal once (iCal/PDF) and the hub reads a file dropped in a config folder (like the drop-box source). Works, but needs a manual refresh when the schedule changes (yearly).
3. **Use the app key** from the community library. Not recommended: a shared third-party credential, may be revoked, and it is the exact thing the policy says not to rely on.
4. **Drop the epic** and close #916-#918.

If option 1 or 2 is chosen, #916 can be rescoped: parser for the iCal feed, `WasteSource` unchanged otherwise (daily poll, 24 h minimum), and #917/#918 stand as written.

## Fixtures

Only the "apikey is empty" response was captured. No schedule fixtures exist, and none contain addresses or personal data.
