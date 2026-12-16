# Site-wide behaviour: where a rule lives, how it is applied

North star: the built HTML says what the page does; JavaScript only adds what cannot exist before the browser runs.

- **Owner first.** One site's rule → that site's repo. One company's sites → its kickstart profile, wrapper skill
  and `_data/site.yml`. The shared template only takes what every site wants: no company names, domains or
  one customer's policy there.
- **Lowest rung that works:** authored HTML for one-offs (`target`, `rel`, `loading` on the element) → build time
  for a repeated rule (layout, include, or an Eleventy transform driven by `_data/site.yml`) → runtime JS only for
  markup that exists only in the browser, set by the component that creates it. No page-wide DOM rewrite or
  click/focus interceptor to patch markup the build could emit.
- Standard HTML before an invented attribute (`target="_self"`, not a custom `data-*` opt-out).
- A UX request against common guidance (forced new tabs, autoplay, pop-ups): build it scoped to the sites that
  asked, and name the trade-off once with a source (new tabs: WCAG techniques
  [G200](https://www.w3.org/WAI/WCAG22/Techniques/general/G200), [G201](https://www.w3.org/WAI/WCAG22/Techniques/general/G201)).
- Check the rule in `_site/` (it holds without JS) and dynamic content after it appears.

Example (2026-11): "external links open in a new tab, except KampAdmin" landed as a runtime script with
`kampadmin.be` hardcoded in the shared template and was reverted. Right shape: an opt-in Eleventy transform
reading `_data/site.yml` in the company's sites; the credit line keeps its authored `target="_blank"`.

## Data from an outside system: build time or runtime

> [!IMPORTANT]
> **Split by how fast a fact changes; sync it with code, not a model.**
> - **Slow facts** (offer, periods, prices, texts, photos: a few changes a season) are baked into static HTML.
> - **Fast facts** (free places, sold out) are never baked. A small script on the page fetches them from a public,
>   CDN-cached JSON endpoint. Because of this split, a **daily** sync is enough.
> - **The sync is a deterministic job, not an LLM turn.** It fetches the source's public JSON, validates it
>   (schema, row count not collapsed), and writes **one canonical data file** to the site repo, e.g.
>   `_data/<name>.json`. Canonical means sorted by stable id, with no timestamps, counters or fast facts in it.
>   The templates render everything from that file, so the build works when the source is down.
> - **Commit only when the bytes differ.** An unchanged day leaves no commit, no build and no AI. One commit per
>   real change, with a deterministic summary message (`Offer: 2 added, 1 removed, 3 changed`), never a "sync"
>   commit or a run date.
> - **Schedule:** once a day before business hours (about 06:00 local). A site that needs same-day edits gets a
>   few weekday business-hour slots, never an hourly round-the-clock cron.
> - **The LLM only repairs.** It steps in when validation or the build fails: the sync pauses for that site, the
>   live site stays as it was, and the model proposes a fix to the mapping or templates as a PR that a person
>   reviews against a green preview. It never commits data itself.
> - **Least privilege:** a data commit needs only repo contents write (the push deploys). Use no per-site tokens and
>   no Actions permission.

Same ladder for data (offer, prices, availability). Decide by **freshness**, not size:

| | Build time (snapshot in the page, regenerated + redeployed) | Runtime (one fixed, CDN-cached URL per page) |
|---|---|---|
| Fits | data that changes per season; also large sets (compact columns/rows compress well) | data that must be right to the minute (spots, sold out) |
| Costs | stale until the next build; needs a regenerate trigger (on change, or daily) | a fetch on every visit; API down = empty page, so show a fallback link |

- Fetch the whole set once and filter in the browser up to ~1000 items. Beyond that, filter on the server
  (query params), which loses the shared CDN cache: only then.
- Don't bake "stable" lookup tables while fetching the main rows live: little saving if the API already
  inlines them, and a new lookup row breaks rows until the next build.
- One page per item (generated at build time, front matter = id) is for SEO text; the live parts load on it.
- Reference: KampAdmin `site-demo-jeugdwerk` `/zoeker/` (runtime), `/snelzoeker/` (build time), `/kaart/` (runtime + map).

## Cards and tiles: the whole card is the link

A card or tile that leads to a page (offer tile, theme card, news item, search result) opens that page from
**anywhere on the card**, image included, not only from its title or a small button. Visitors tap the photo first,
especially on a phone.

- One real link, the title's `<a>`, stretched over the card: `.card { position: relative }` +
  `.card-title a::after { content: ""; position: absolute; inset: 0 }`. No `onclick` on the card, no second link
  around the image (an image-only link needs an alt that says where it goes, and doubles the tab stops).
- Other actions on the card (Inschrijven, a second link) sit above it: `position: relative; z-index: 1` on their
  wrapper, so they keep their own target.
- Show it: hover lifts the card or underlines the title, `:focus-within` outlines the card.
- Check at 390 and 1280 px: a click on the image and on the text opens the page, a click on each button does its
  own thing (Playwright: `mouse.click` on coordinates; `locator.click` on the image refuses because the stretched
  link covers it, which is the proof it works).

## Dropdown in the main nav, without a framework

A `<button aria-expanded aria-controls>` + `<ul>`; the parent item is the button, not a link. CSS opens it on hover
only under `@media (hover: hover)`; ~25 lines of JS toggle a class + `aria-expanded` on click, close on Escape (focus
back to the button), on focus leaving, and on an outside click. At phone width let the panel span the nav width,
else it runs off-screen. Check one line at 1280 px and the open panel at 390 px.
