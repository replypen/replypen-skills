# Maps on a site (Mapbox)

Facts verified 2026-11-27 (search, pins) and 2026-12-09 (static map, account plans). Docs change fast: read the
current version as Markdown via [docs.mapbox.com/llms.txt](https://docs.mapbox.com/llms.txt) (every page has a
`.md` twin; the Docs MCP `https://mcp-docs.mapbox.com/mcp` needs no key).

## 0 · Which map

| The page needs | Use | Per visit | Cookies / consent |
|---|---|---|---|
| "Where are we": one address, a pin, a route link (contact page, footer, "make an appointment") | **Static map** (§ 3): one `<img>` | 1 image request | none: no script, no cookie |
| Several places, pan and zoom, pins ↔ a list | **Interactive map** (§ 5), Mapbox GL JS | 1 map load | none needed by default; it sends telemetry to `events.mapbox.com` |
| Type a town → results nearby | **Place search** (§ 4) + the interactive map | 1 request per keystroke (debounced) | none |
| A map but no Mapbox account | MapLibre + OpenFreeMap (no token), or a self-rendered OSM image | none | none |

Default for a small-business site: the static map. It is the old Google Maps embed without Google's cookies or
its ~1 MB of script, and it styles in the site's colours. Link it to directions:
`https://www.google.com/maps/dir/?api=1&destination=<url-encoded name, street, zip city>`.

> [!IMPORTANT]
> **One Mapbox account per company that owns the sites**, e.g. one for all KampAdmin sites. A big client may get
> its own account, but only in the client's name and on the client's card, so it can take the account over.
> Mapbox's [ToS](https://www.mapbox.com/legal/tos) forbids extra accounts "for the purpose of not exceeding the
> monthly free usage credits" and lets Mapbox bill what you saved. That rules out `info+x@` accounts of our own
> made for a second free tier.

## 1 · Account: demo or standard

Sign-up offers **Start without a card** ([demo access](https://docs.mapbox.com/accounts/guides/demo-access.md)) or
**Add a card now** (standard, pay as you go).

| | Demo (no card) | Standard (card on file) |
|---|---|---|
| Tokens | only the default public token: **no URL restriction, no rotation, no new tokens** | one token per site, URL-restricted, rotatable |
| Free per month (2026-12-09) | caps: 5K static images, 5K web map loads, 20K static tiles | 50K static images, then $1 per 1,000 ([pricing](https://www.mapbox.com/pricing#static-images-api)) |
| Over the limit | **every API stops** until a card is added; never billed | billed; no spending cap, set [usage alerts](https://console.mapbox.com/account/settings/usage-thresholds) |
| Studio styles, Statistics | yes | yes |

Demo is right for previews and teasers (zero money risk). Before a site goes live on its real domain, add the
company card, choose **Rotate token** (the old demo token dies, so update `_data/mapbox.yml`), then make one
restricted token per site (§ 2). Mapbox never upgrades an account by itself.

## 2 · Token (public: it ships in the page, so it is not a secret)

- **Where it goes:** the site repo's `_data/mapbox.yml` (`public_token: pk.…`, plus `style` and pin colour). Pages
  read it at build time (`{{ mapbox.public_token }}`) or pass it to JS with `window.MAPBOX = {{ mapbox | jsonify }}`.
  No secret store and no deploy change; a chat edit can paste it too.
- **Standard account:** Account → Tokens → Create a token. Name after the site (`site-heyo - kaart`). Public scopes
  only: `styles:tiles`, `styles:read`, `fonts:read` (Geocoding works with any token).
- **URLs** (no wildcards, ≤ 100; a listed domain covers its own subdomains): the live domain, `localhost` and the
  exact workers.dev host. A preview `<branch>-<site>.<account>.workers.dev` is a sibling, not a subdomain: add
  each preview host you need. Never bare `workers.dev`.
- **Check it** (~1 min after creating): a request with `-H "Referer: https://<live>/"` returns 200, any other
  referer 403. Browsers send the Referer only if the site's `Referrer-Policy` is not `no-referrer`/`same-origin`
  (`strict-origin-when-cross-origin` is fine).
- **Usage per site:** Statistics filters by token. No usage API.

## 3 · Static map (Static Images API)

`https://api.mapbox.com/styles/v1/<user>/<style_id>/static/pin-l-<icon>+<hex>(<lng>,<lat>)/<lng>,<lat>,<zoom>,0/<w>x<h>@2x?access_token=pk…`
([docs](https://docs.mapbox.com/api/maps/static-images.md); `w`,`h` ≤ 1280; maki icons such as `dentist`,
`hospital`, `school`).

- **Size = the size it shows at.** Request the CSS size of its box (`@2x` for sharpness). A 640 px image squeezed
  into a 330 px card halves the street names. Phones: a `<picture>` with
  `<source media="(max-width: 600px)">` at 360 px wide, so the browser fetches one image, never both.
- **Markup:** `<a href="<directions>"><picture>…<img … width height loading="lazy" decoding="async" alt="…"></picture></a>`.
  Alt names the place and where the link goes (`Kaart: <name>, <street>, <city>. Opent de route in Google Maps`).
- **Attribution:** keep it in the image (default). With `attribution=false` you must show "© Mapbox
  © OpenStreetMap" on the page yourself.
- **Zoom 15** shows the streets around the address; buildings appear only from 16.
- **Cache:** responses carry `max-age=43200`; a style change takes up to 12 h to show.
- **CSP:** `img-src https://api.mapbox.com`. Nothing else.
- **Coordinates:** pin from a stored, licensed source (Geopunt, OSM with its credit, the business profile), never
  from a temporary Mapbox geocode (§ 4 rules).

### A style in the site's colours

Classic styles (`light-v11`, `streets-v12`) work with the Static Images API; the newer Standard styles do not.
`light-v11` paints every colour as `hsl(220, s%, l%)`, so one swap tints it: give each grey the site's brand hue
(+5-12 % saturation), set land (`land`, `land-structure-*`) to the site's light background and water
(`water`, `waterway`) to a soft brand tint. Fetch `GET /styles/v1/mapbox/light-v11?access_token=pk…`, rewrite, drop
`id`/`owner`/`created`/`modified`/`draft`, then Studio → New style → **Upload** (works on demo access; the Styles API
needs a secret token, which demo cannot make). Pin = the brand colour. One style per site, named after the repo.

## 4 · Place search: Geocoding v6, not the Search Box API

`GET https://api.mapbox.com/search/geocode/v6/forward?q=…&access_token=pk…`
([docs](https://docs.mapbox.com/api/search/geocoding.md)). Billed per request with 100k free per month,
far cheaper than Search Box sessions. Results from live tests on 2026-11-27:

| Knob | Use | Why (tested) |
|---|---|---|
| `country=be` | Always; ISO code = a hard filter (`be,nl` for two countries) | Without it, "Bree" returns Breezewood, USA first |
| `types=place,locality,postcode` | Municipalities, sub-municipalities, postcodes; no streets | `place` alone misses Wilsele (a `locality`) |
| `language=nl` | The site's language | "Bergen" and "Luik"; "Liège" still finds Luik |
| `proximity=<lng>,<lat>` | Soft bias toward the region (Flanders: `4.45,50.95`) | "Hal" gives 4 suggestions instead of 1; "Mons" finds Bergen |
| `bbox=minLng,minLat,maxLng,maxLat` | Hard area limit, only for a strictly regional site | It cuts off everything just outside the box |
| `limit=5`, `autocomplete=true` | Suggestions while typing (max 10) | — |

Client side: debounce 250 ms and start from 2 characters (every keystroke is billed); only the newest response may
render; put an exact name match first (autocomplete puts "Herentals" before "Herent").

**Rules** (Temporary Geocoding, Product Terms 2.7): never store or cache a result (not in KV, not in the URL);
never show its latitude or longitude; using it in memory to filter, sort by distance or place on a map is allowed.
A shareable link keeps the place name (`?plaats=Herent`) and geocodes again on load. Storing coordinates needs
`permanent=true` (paid, card on file).

## 5 · Interactive map with pins (Mapbox GL JS)

Load `https://api.mapbox.com/mapbox-gl-js/vX.Y.Z/mapbox-gl.{js,css}`, pinning a release at least 2 weeks old
(npm `mapbox-gl`).

- **CSP** ([guide](https://docs.mapbox.com/mapbox-gl-js/guides/security-and-testing.md)): `script-src` and
  `style-src https://api.mapbox.com`, `connect-src https://api.mapbox.com https://events.mapbox.com`,
  `worker-src blob:`, `img-src data: blob:`.
- **Load on view:** start the map only when it scrolls into view (IntersectionObserver); every map load is billed.
- **Pins:** one GeoJSON source with `cluster: true`, one pin per location, several items sharing one pin
  ([cluster example](https://docs.mapbox.com/mapbox-gl-js/example/cluster.md)); clicking a cluster runs
  `getClusterExpansionZoom` → `easeTo`.
- **Tile ↔ pin:** hovering a tile shows one DOM `Marker` halo at its location (also inside a cluster); hovering a
  pin highlights its tiles, a cluster those of all its pins (`getClusterLeaves`); clicking a pin opens a `Popup`
  built with `textContent`, never `innerHTML` with API text, and scrolls the list to the tile.
- **After a search:** draw the radius as a dashed polygon plus an origin `Marker`; fit to the origin plus its
  results, not the whole circle, so close pins don't merge into one cluster.
- **Phones:** `cooperativeGestures: true` so the page still scrolls past the map; the map sits above the list.
- **Style:** the same tinted style as § 3 (`mapbox://styles/<user>/<id>`).

Working reference (~280 lines, camps): [`kampadmin/site-demo-jeugdwerk`](https://github.com/kampadmin/site-demo-jeugdwerk)
(private), `/kaart/` (`kaart.html`, `assets/ka-kaart.js`).
