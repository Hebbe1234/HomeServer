# Parcels (epic #23)

Follow parcels by tracking number. Status comes from the 17TRACK Tracking API
(`https://api.17track.net/track/v2.2`, key in the `17token` header, read 2026-12-29 from
<https://plus.17track.net/docs>).

## Terms check

- The API docs and pricing page were read. Neither says anything that forbids personal,
  low-volume use of an API key; the API is a keyed, documented service, not scraping.
- The terms page linked from the docs (`https://www.17track.net/en/about/licensing`) renders
  no clause text to an automated reader, and `/en/terms` is a 404, so no explicit prohibition
  could be found. The owner registers the key himself (#1885) and so accepts the terms in
  the sign-up flow.
- The pricing page lists a free plan of 50 shipments a month, but ties it to the Shopify
  app; the API quota is unclear. `POST /getaccountquota` shows the real quota once there is
  a key. We stay far below any limit: one parcel at a time, a poll every 2 hours.

## Request shape

Both calls are `POST`, headers `Content-Type: application/json` and `17token: <key>`, body a
JSON array of up to 40 objects.

- `/register`: `[{"number": "RR123456789CN", "carrier": 3011}]` (`carrier` optional, detected
  when omitted). Answer `{"code": 0, "data": {"accepted": [...], "rejected": [{"number",
  "error": {"code", "message"}}]}}`.
- `/gettrackinfo`: `[{"number": "RR123456789CN"}]`. Answer `data.accepted[].track_info` with
  `latest_status.status`, `latest_status.sub_status`, `latest_event`, `time_metrics`
  (estimated delivery) and the event list. It does not trigger a new carrier fetch.

## Status vocabulary

17TRACK `latest_status.status` and where `homeserver.parcels.parcel_status` maps it:

| 17TRACK              | ours               |
| -------------------- | ------------------ |
| `NotFound`           | `registered`       |
| `InfoReceived`       | `registered`       |
| `InTransit`          | `in_transit`       |
| `AvailableForPickup` | `out_for_delivery` |
| `OutForDelivery`     | `out_for_delivery` |
| `Delivered`          | `delivered`        |
| `DeliveryFailure`    | `exception`        |
| `Expired`            | `exception`        |
| `Exception`          | `exception`        |
| anything else        | `unknown`          |

## REST

`GET /parcels` (active first), `POST /parcels` (`number` 1-50 characters, `label`; 409 when the
number is already followed, 422 when empty or too long), `PATCH /parcels/{id}` (`label`,
`carrier`, `archived`), `DELETE /parcels/{id}`.

## Screens

The Day screen sidebar shows a `parcels` card ("On its way", count, next ETA, out for delivery
highlighted) only while a parcel is active; it links to `#/parcels`, the page with the active
parcels, an add form (number and label), delete, and a folded "Delivered" list. The daily brief
gets a "Parcel out for delivery today" heads-up line. The card is private (hidden in guest mode).

## Source

`ParcelsSource` (`sources/parcels/`) runs every 2 hours when `HOMESERVER_PARCELS_API_KEY` is
set (otherwise the source is not registered). It polls parcels that are neither delivered nor
archived. A parcel whose status is still `unknown` is registered first (an "already
registered" answer counts as success); a failed registration leaves it `unknown` and is retried
on the next run. `delivered_at` is set once, when the parcel is first seen delivered, and the
parcel is archived 7 days later. A 429, 5xx or other failure for one parcel leaves its previous
status, the other parcels are still updated, and the run is marked failed. The key travels only
in the `17token` header; errors carry the HTTP or API code only and the httpx logger is held at
WARNING.
