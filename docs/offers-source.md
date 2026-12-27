# Offers source spike (#1751, epic #1652)

Date of research: 2026-12-27. Verdict: **NO-GO**.

## Question

Can the hub fetch weekly folder offers (tilbud) for Netto, Rema 1000 and Foetex
once a day, for personal non-commercial use, without a key, within the legal
terms of the provider?

## Salling Group developer portal

- URL: https://developer.sallinggroup.dev (the old `developer.sallinggroup.com`
  host does not resolve from the dev host; `api.sallinggroup.com` redirects to
  the `.dev` portal).
- API reference (https://developer.sallinggroup.dev/apireference) lists five
  APIs: Anti Food Waste, Product Suggestions, Stores, Holidays, Jobs.
  None is a weekly offers / folder API. Food-waste is the near-expiry feed
  already covered by Rescue shelf (#604).
- Auth: sign-up with a Salling Group Profile, then an API key (front-end
  integrations) or a token. A probe of `https://api.sallinggroup.com/v1/food-waste/`
  without credentials returned HTTP 401.
- The Terms/Quota pages are linked from the reference but were not read.
- Finding: no offers API exists, and what exists needs a key. Per the
  no-credentials rule this is not worked around.

## Tjek / eTilbudsavis

- Public site https://etilbudsavis.dk; `robots.txt` says `User-agent: *` /
  `Allow: /`. Per the scraping policy robots.txt is not enough.
- `https://api.etilbudsavis.dk/v2/dealers` and `/v2/offers?limit=1` answer HTTP
  200 with JSON and no key. An offer has `heading`, `description`,
  `pricing.price`, `pricing.pre_price` (usual price, often null), `quantity`,
  `run_from`/`run_till`, `dealer`. The data shape would suit the epic, but the
  endpoint is undocumented and unofficial (the official route is a customer
  agreement with API keys).
- Every API response carries the header
  `link: <https://tjek.com/terms>; rel="terms-of-service"`, so the API points at
  these terms. Page "Tjek - Terms & Conditions", latest revision
  21 February 2023, read 2026-12-27:
  - 8.2: "The Customer may only use Tjek's APIs to deliver and display the agreed
    Services on the Customer's own platforms and in accordance with Tjek's
    instructions and technical documentation."
  - 8.3: "Any use of Tjek's APIs or API-based content outside Tjek's or the
    Customer's own platforms ... and any commercial use of such content by third
    parties, requires Tjek's prior written approval and all necessary consents
    from the relevant rights holders."
  - 8.4: the Customer must not "allow third parties to systematically fetch or
    re-use content hosted by Tjek via the Customer's apps or websites".
  - 11.2: the agreement does not transfer or license any intellectual property
    or data rights.
- The terms are written for business customers; there is no personal or
  non-commercial use clause and no consumer terms page was found (guessed
  consumer URLs returned 404; the site links only `/privatlivspolitik`).
  Use is limited to the customer's own platforms and systematic fetching is
  not licensed. A daily scheduled pull into the hub is systematic fetching of
  content Tjek hosts, with no licence. The folder content is also the shops'
  own, with rights held by the retailers.

## Verdict

- Salling: no-go. No offers endpoint, key required.
- Tjek/eTilbudsavis: no-go. Technically keyless and well shaped, but the terms
  it advertises give no right to use outside a customer agreement, and the
  scraping policy says to stop where terms forbid.
- No fixtures recorded: storing a fetch would be the unlicensed copying the
  verdict rules out. Only one dealers list and one offer were requested during
  the spike, nothing is stored.

## Stability notes

Unofficial endpoint, no versioned contract, may change without notice; the
official route needs a key and an agreement. Both are needs-human territory.

## Consequences for #1652

Per the epic assumptions, children after the spike are closed: #1752, #1753,
#1754, #1755. No manual "type this week's deals" fallback unless the owner asks.
Owner options: ask Tjek (hello@tjek.com) for written approval for personal use,
or request a manual-entry variant.
