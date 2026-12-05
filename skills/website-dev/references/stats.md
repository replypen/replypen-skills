# Visitor statistics: ReplyPen's own counter

A site counts its own traffic through ReplyPen (no Google Analytics): visits, pageviews, visible time, landing
page, channel (search, AI, social…), campaign, country/region, device. Read it with `rp project site stats`; the
monthly findability report shows it. Files: [assets/stats/](../assets/stats/) (also wired into `replypen/site-template`).

> [!IMPORTANT]
> The site owner is controller and chooses the mode. `baseline` sends a pageview beacon **before consent**
> without cookies or identifiers: a grey zone under the Belgian DPA's reading of ePrivacy 5(3) (no CNIL-style
> exemption exists in Belgium). Same stance as Plausible, Fathom, Cloudflare Web Analytics; not regulatory
> clearance. A site that must not take that risk uses `consent`.

## One switch: `stats` in `_data/site.yml`

| Mode | Before consent | After `analytics` consent | Banner |
|---|---|---|---|
| `off` (template default) | nothing | nothing | no |
| `baseline` | pageview + visible time, no cookie, no id | same | not for this |
| `full` | as baseline | + `rp_vid` (13 months) and `rp_sid` (30 min): users, sessions, bounce | required |
| `consent` | nothing | pageview + visible time | required |

`full`/`consent` need the banner: add the `analytics` category in `_data/cookies.yml`; `full` also the two
`rp_*` rows (commented in the template's `cookies.yml`), so refusing clears them.

## Files (copy from [assets/stats/](../assets/stats/), dropping `.txt`)

| File | Role |
|---|---|
| `assets/pulse.js` | Beacons `view` on load (once visible) and `leave` with visible ms on hide (≤ 30 min per pageview) to `stats_endpoint`. Sends nothing under Global Privacy Control / Do Not Track, in automation, or off the host in `url` (previews, localhost). Reads consent from `window.kaConsent` / `ka:consent` ([consent.md](consent.md)); in `full`, accepting on a page whose view already went out sends one `consent` event with the ids (a consented twin, not a second view). Test: `node --test skills/website-dev/assets/stats/pulse.test.mjs`. |
| `_includes/stats.html` | In `<head>` **after** `consent.html`: renders nothing unless `stats` is `baseline`, `full` or `consent`. Front matter `stats_path` replaces a page's URL in the beacon: `404.html` sets `stats_path: /404` (a typed URL can hold an e-mail address). |
| `_data/site.yml` | `stats` and `stats_endpoint: "https://e.replypen.com/v1/<project>[/<tenant>]"` (kickstart fills it). |
| `_headers` | CSP `connect-src 'self' https://e.replypen.com`. |

Personal data in a URL (e-mail address, ≥ 6-digit number, UUID, long letter+digit token) is replaced by
`[redacted]` in paths and dropped from UTM values by the collector before anything is stored, consent or not.

## Privacy text (add to the site's privacy or cookie page when switching on)

- nl: "We tellen bezoeken aan deze site: welke pagina's, hoe lang, via welke weg, uit welk land en welke regio, op welk soort toestel. We plaatsen daarvoor geen cookies en bewaren geen IP-adres: de cijfers zijn enkel totalen. ReplyPen verwerkt ze voor ons in de EU. Niet meegeteld worden? Zet Global Privacy Control of Do Not Track aan in je browser."
- en: "We count visits to this site: which pages, for how long, how visitors arrive, from which country and region, on what kind of device. We set no cookies and keep no IP address: the figures are totals only. ReplyPen processes them for us in the EU. Prefer not to be counted? Turn on Global Privacy Control or Do Not Track in your browser."
- `full` adds: "Met jouw toestemming plaatsen we twee cookies (rp_vid, 13 maanden; rp_sid, 30 minuten) om terugkerende bezoeken te herkennen."

## Check (real browser, fresh profile, on the live host)

No cookie before a choice; one `204` to `e.replypen.com` per pageview; refuse → no `rp_*`; accept (`full`) →
`rp_vid` + `rp_sid`; a branch preview sends nothing. Next day: `rp project site stats --month <YYYY-MM>` shows
the visits.
