# Password gate: a site that is not public yet

A small password in front of a proposal or rebuild, so the owner feels it is private and bots don't read it.
**Low stakes by design**, not access control: the page is `noindex` too, and a leaked password is a shrug.

```mermaid
flowchart LR
  R[request] --> G{site-gate.js}
  G -->|/replypen-revision.json| A[assets]
  G -->|cookie, Basic auth or ?toegang=| A
  G -->|else| P[401 password page]
```

## One source of truth

The password lives **only** in `.github/workflows/site-access.json` (`{"_why": "<link here>", "password": "…"}`)
in the private site repo; `_why` tells a reader the hard-coded password is deliberate. `site-gate.js` imports it, so wrangler bundles it into the live deploy and every branch preview:
no Cloudflare secrets, no per-preview step, nothing on a laptop. ReplyPen reads the same file at the
commit it checks and sends it on its readiness check and screenshots. Both files sit in
`.github/workflows/`, which the chat agent cannot edit, so a chat edit never opens the gate.

## Commands

`python3 -I scripts/site_gate.py <on|off|link> <site-checkout> …` (idempotent; see its header):

| Need | Command |
|---|---|
| Gate a new site, or upgrade one gated with the old `SITE_PASSWORD` secret | `on <dir>` (keeps the stored password, else makes one) |
| New password | `on <dir> --password <new>` |
| The owner's link | `link <dir> <preview-or-live-url>` → `…/?toegang=<pw>` (cookie, 30 days, per host) |
| Go live | `off <dir>`: plain static assets again |
| Go live but keep a few pages private (an owner's overview, the proposal) | `on <dir> --paths /overzicht /voorstellen`: only those pages and what sits under them; the rest is public. Give each page `noindex` and keep it out of the sitemap. `--paths` with no value gates the whole site again |

Then commit on a branch, push over SSH (a token without `workflow` scope cannot push `.github/workflows/`),
check the preview: anonymous `/` → 401, `/replypen-revision.json` → 200, `curl -u x:<pw>` → the page.

Upgraded from the old `SITE_PASSWORD` secret? Once `main` deploys green, delete the leftover Worker secret
(`wrangler secret delete SITE_PASSWORD --name <worker>`, with the account's Workers-write token): dead
weight that only confuses which copy counts. Safe: the delete redeploys the current code, and an old-gate
branch without the secret answers 503, never open. It touches a live site, so it needs the site owner's go.

## Limits (accepted)

- A deploy carries the password of its own commit: an older branch preview keeps the old one until it
  redeploys. A branch cut before the gate went on is open until it merges `main`.
- The password stays in git history; never reuse it anywhere else.
- Secret scans (gitleaks pre-push) would flag it: `on` writes a `.gitleaks.toml` that allowlists only
  `site-access.json`; a repo with its own `.gitleaks.toml` gets a note to add that path.
- Each preview host needs its own `?toegang=` link (the cookie is per host); the browser prompt always works.
- Gate on with no password in the file → every page 503, never open.
