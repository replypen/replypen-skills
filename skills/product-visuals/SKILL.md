---
name: product-visuals
description: "Show a SaaS product screen on a website or help article without a real screenshot session: a drawn HTML mock with synthetic data, rendered to PNG/WebP (click to enlarge) or embedded as a mini step-by-step tour. Use for help-center screenshots, feature visuals, \"click here, then here\" walkthroughs, or re-rendering an existing visual."
---

# product-visuals

Edit in [replypen/replypen-skills](https://github.com/replypen/replypen-skills) only: installed copies are overwritten on update.

One HTML fragment per screen is the source of both outputs, so a picture and a tour never drift:

| Output | How |
|---|---|
| Screenshot (PNG/WebP) | `scripts/render.py` crops the fragment's stage at 2× and writes the image |
| Mini tour (3-6 steps) | the site includes the same fragment; `pv.js` adds Back/Next, the highlight moves per step |
| Enlarge on click | `<a href="big.webp" data-pv-zoom>` around an `<img>`, or `data-pv-zoom-all` on a container (wraps every `<img>`) |

The site's `AGENTS.md` names where its fragments, product CSS and images live; this file is the method.

## The loop

1. **Copy** [assets/starter.html](assets/starter.html) to `<site>/visuals/<screen>-<task>.html` (or copy a sibling visual of
   the same product, usually closer). Keep `pv-*` classes; put the product look (colours, app chrome, card styles) in one
   site stylesheet named in the root's `data-pv-css="/assets/a.css /assets/b.css"`. HTML is cheap: copy a screen and
   edit the words rather than adding placeholders or JSON.
2. **Write true UI copy.** Every label, button and message as the product shows it today (grep the product's source
   for the exact strings). Synthetic data only: example.com addresses, invented names and orders, never a real customer.
3. **Steps** (optional): `<ol class="pv-steps">`, one `<li>` per step, the task in the reader's words with UI labels in
   `<strong>`. Inside `.pv-stage`, `data-show="2 3"` keeps an element only on those steps and `data-glow="2"` rings
   the thing to click on step 2 (`data-glow="all"`: always, for a static screenshot). Without JS the reader gets the
   authored step (`data-cur`) and the numbered list.
4. **Render and look:**
   `uv run --script <skill>/scripts/render.py visuals/x.html --static public -o /tmp/x.png --all-steps`
   then open every image (an agent: read the PNG) and compare with the product: right labels, right highlight,
   nothing clipped or overlapping. Iterate until it matches. `--static DIR` is where the site's `/assets/...` URLs live.
5. **Publish the image** into the site's image folder: `-o public/assets/help/x.webp --step 2 --max-width 1600`.
   Embed it as the site writes images (a Markdown image inside a `data-pv-zoom-all` article, or a `<figure class="pv-fig">`
   with `<a data-pv-zoom>`). Alt text says what the screen shows, including the highlighted control.
6. **Embed a tour** with the site's include (Eleventy/Jekyll `{% include "visuals/x.html" %}`, Astro: import `?raw` and
   `set:html`), plus `pv.css`, the product CSS and `pv.js` (external file: fine under `script-src 'self'`).
7. **Check:** `render.py check visuals/*.html` (no inline `style=`/`<script>`/`on*=`, `alt` on images, a tour has a
   `.pv-stage`), then the page at 390 and 1280 px: Back/Next work, the image enlarges and Escape returns focus.

## Files

- `assets/pv.css`, `assets/pv.js`: copy them unchanged into the site (e.g. `public/assets/`); theme with the `--pv-*`
  variables on your product class, never by editing the copy. `assets/starter.html`: a 3-step example.
- `scripts/render.py`: `render.py SRC -o OUT [--step N | --all-steps] [--width W] [--max-width PX]`; `render.py serve SRC`
  prints a live URL to click through the tour in a browser; `render.py check SRC…` lints. A fragment is wrapped in a white
  harness page; a full `<html>` document is rendered as-is. Needs `uv`; the first run downloads Chromium.

## Rules

- A visual teaches a click: the highlighted control and the resulting state must match the real product. When the
  product changes a label, change the fragment and re-render every image made from it (the file names say which).
- Keep a tour to 3-6 steps of one task; no autoplay, no simulated typing.
- Set `data-pv-width` on the root to the mock's design width: the image renders at it and `pv.js` zooms the tour to
  the column, so a tour keeps the screenshot's shape instead of reflowing into a squeezed square. Pick it so text
  stays legible at the site's column width (960 in a 720 px column ≈ 10.5 px text). Stages up to 640 px reflow at
  real size: hide secondary panes there with `@container (max-width: 640px)` in the product CSS (it must read at 390 px).
- No real logos or trademarks of other products in the chrome; draw a generic window.
- A chat agent without a browser can edit fragments and run `render.py check`; whoever previews the change renders
  the images and looks at them before publishing.
