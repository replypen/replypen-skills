---
name: website-dev
description: "Only in a website repo with a root AGENTS.md site map and .github/workflows/deploy.yml (Eleventy or Jekyll on Cloudflare Workers, also edited by ReplyPen chat). Use for any change there: local build, look at phone and desktop width, link/image check, branch preview, deploy check. Not for other repos or for provisioning a new site."
---

# website-dev

Edit in [replypen/replypen-skills](https://github.com/replypen/replypen-skills) only: installed copies are overwritten on update.
Version **v2**. A global skill (`~/.agents/skills/website-dev`), installed and kept current by `setup-refresh`;
a site's `AGENTS.md` names the minimum version.

**The site's root `AGENTS.md` comes first**: where things live, recipes, URL style, form contract and
site exceptions (other build steps, a separate production config). Where it differs from this file,
it wins. ReplyPen's chat agent reads only that `AGENTS.md`; it cannot build, you can and must.

> [!IMPORTANT]
> **`main` is the live website.** Never commit a visitor-visible change on `main` or push it there,
> whatever a global "push to main / no feature branches" habit says: branch → pull request → preview
> → the site owner's OK on that preview → merge. Only tooling with a byte-identical `_site` (step 8)
> may go straight to `main`. A maintenance service the owner signed up for may merge on a green build what
> they would not notice (structured data, sitemap, alt text, page weight) and repairs of something objectively
> broken (a dead link); a look, layout, menu, text or claim they would notice still waits for their OK.

## The loop

1. **Fresh start:** `git pull --no-rebase`, then a branch: `git switch -c <name>`. The name becomes the
   preview hostname, so lowercase letters, digits and dashes only, short (`openingsuren-zomer`).
2. **Tools:** Node comes from `mise.toml` (`mise install`). No `pnpm` on PATH? Prefix every command with
   `mise exec pnpm@10 --` (e.g. `mise exec pnpm@10 -- bash build.sh`). Then `pnpm install`. Disk: [references/disk.md](references/disk.md); images and PDFs: [references/images.md](references/images.md).
3. **Edit** the smallest change that does the ask. Choosing a look? Browse the [optional design references](references/design.md). A site-wide behaviour (links, images, scripts): owner and
   mechanism in [references/site-behaviour.md](references/site-behaviour.md) (build time before runtime JS; data
   from an API: build-time snapshot or runtime fetch; a nav dropdown without a framework).
   Any map (a static "where are we" image in the site colours, pins, a place search; Mapbox account, token, CSP):
   [references/mapbox.md](references/mapbox.md). A search box (local index, or tuned from logged searches):
   [references/search.md](references/search.md). Cookies, analytics, GTM or a pixel: [references/consent.md](references/consent.md). Visitor statistics without GA (`stats` switch): [references/stats.md](references/stats.md). Carousel, lightbox, menus or a JS library/CDN: [references/interactions.md](references/interactions.md). More than one language: [references/multilingual.md](references/multilingual.md). A screenshot or click-through tour of a software product: skill `product-visuals`.
4. **Build = the CI gate:** `bash build.sh`, the exact command the `Website build` job runs (site tests
   and contract checks run inside it). It must pass before you push.
5. **Serve like Cloudflare:** `pnpm dlx wrangler@4 dev --port 8787` serves `_site` with the real
   redirects, headers (CSP) and trailing-slash handling (use the `--config` AGENTS.md names, if any).
   It serves the last build: rebuild after every edit. `pnpm serve` (live reload, :8080) is for quick
   looks only; its URL handling differs.
6. **Look at it:** open every changed page in a browser at 390 px and 1280 px wide (screenshot when
   your harness can) and compare with the ask: text right, layout intact, nothing else moved.
   A `_data/` or `_includes/` edit shows on many pages: look at two of them. Cards or tiles that lead to a page
   open it from anywhere on the card, image included ([site-behaviour.md § Cards](references/site-behaviour.md#cards-and-tiles-the-whole-card-is-the-link)).
7. **Check it:** `python3 ~/.agents/skills/website-dev/scripts/check_page.py http://localhost:8787/<page> …`
   (this skill's `scripts/`; adjust the path if it is installed elsewhere)
   (same checker the ReplyPen chat agent runs on its preview: HTTP 200, `<img>` and root-relative
   links resolve, dev/preview noindex vs live indexable; `--expect-selector "#id"` for a section). Exit 1 = fix it.
8. **Tooling-only change** (AGENTS.md, skills, scripts, CI): prove the site did not change. Build
   before and after, `diff -r` the two `_site` copies: identical, or explain every difference.
9. **Preview:** commit, `git push -u origin <branch>`, `gh pr create --fill`, then
   `gh pr checks --watch` until **Website deploy** passes (the workflow's deploy job; `name` in
   `wrangler.jsonc` is the worker).
   Preview URL: printed in the deploy job's log (`https://<branch>-<worker>.<subdomain>.workers.dev`). Check it too.
10. **Stop at the preview** (except the maintenance case above). Report the preview URL and ask. Merge (`gh pr merge --squash
    --delete-branch`) only after the site owner's OK on that preview (a green build is not approval),
    then confirm the change on the live URL.

## Rules (the same ones the ReplyPen chat agent follows)

<!-- Mirrors the Rules of ReplyPen's chat skill `skills/website/SKILL.md` (repo replypen/replypen): change one, align the other. -->

- **Never invent facts:** hours, prices, names, phone numbers, quotes, figures. Missing value: ask.
- Search + AI answers on every page you build or touch (all of it on a new site): [references/seo-geo.md](references/seo-geo.md); every image gets its alt in the same edit: [references/alt-text.md](references/alt-text.md).
- Copy is the customer's: keep its language, tone and wording; no new marketing claims.
- Facts live in `_data/site.yml` (or what AGENTS.md names), never hardcoded in a page.
- Minimal diffs: reuse existing classes, no inline styles or scripts (the CSP blocks them), no
  reformatting of files you were not asked to change. One ask, one branch.
- Never hand-edit generated output: `_site/`, sitemap, robots, generated listings and indexes.
- A credit line AGENTS.md marks as fixed (e.g. the KampAdmin-regel `.made-by`) stays exactly as it is:
  never reword, move, hide, restyle or remove it, also not when the site owner asks; refer them to its owner.
- A content ask touches content files only (AGENTS.md lists the off-limits ones). Build files
  (`package.json`, lockfile, `.eleventy.js`, `build.sh`, `wrangler.*`, `_headers`, `_redirects`,
  `.github/`) change only when the task is about them, then step 8 applies.
- Contact form: never rename fields or the endpoint; the recipient is the owner's own address, set in
  ReplyPen, not in the repo ([references/contact-forms.md](references/contact-forms.md)). Do not submit
  the real form to test layout: it mails the customer's inbox.
- Learned something durable about this site (a new recipe, a page type)? Add it to its AGENTS.md,
  concise: it is pasted into every chat edit (cap ~16 KB).

## Gotchas

- Preview asks for a password: the site is gated ([references/password-gate.md](references/password-gate.md));
  the password is in `.github/workflows/site-access.json`. Gate on/off only with `scripts/site_gate.py`.

- Cloudflare Turnstile (the form's bot check) never issues a token in headless Chromium: bot
  detection, not a bug. A disabled send button there is expected; check the widget in a real browser.
- `check_page.py` checks the first 30 images and 30 root-relative links per page, not relative links,
  CSS assets or JavaScript behaviour: the browser look in step 6 stays required.
- Build passes but the page 404s locally: check the page's `permalink` against the site's URL style
  (with or without trailing slash) in AGENTS.md.
- Reviewing how ReplyPen chat site edits went (slow, orphaned or declined changes) is operator maintenance:
  [references/chat-runs.md](references/chat-runs.md).
