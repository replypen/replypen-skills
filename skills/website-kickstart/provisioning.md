# Provisioning: `kickstart_site.py` in detail

Edit in [replypen/replypen-skills](https://github.com/replypen/replypen-skills) only. Entry: [SKILL.md](SKILL.md).

## The fleet file

Company data never lives in this skill. The hosting operator (ReplyPen) keeps one JSON fleet file and passes it
with `--fleet` (its wrapper scripts do that for you; ReplyPen's: `replypen-brain-skills`
`skills/website-kickstart/fleet.json` + `scripts/*.py`):

```json
{"hosting": {"<github org>": {"account_name": "…", "account_id": "<32 hex>", "workers_subdomain": "<sub>",
   "deploy_token_env": "<ENV>", "deploy_token_file": "~/.config/…/<file>.env", "replypen_project": "<p>",
   "turnstile_sitekey": "<optional>"}},
 "credit_lines": {"<project prefix>": {"name": "…", "text": "…", "html": "<div class=\"made-by\">…</div>",
   "css": ["/* one line per entry */", ".made-by{…}"]}}}
```

`hosting` = one ReplyPen-managed Cloudflare account per customer GitHub org (self-service, `publish_report.py`);
`credit_lines` = the fixed line a company's sites carry (`made_by.py`), matched by ReplyPen project name prefix.
Without `--fleet` a site gets no credit line and `--self-service` finds no hosting account.

## Self-service (customer team members, own logins)

**Intent:** a customer's own people provision, build and publish their tenants' sites and later move one to the
tenant's domain, with no ReplyPen operator per site. Hosting stays a ReplyPen-managed service: one **Cloudflare
account per customer** under ReplyPen's login ("ReplyPen Sites - <Customer>"), because Workers tokens are
account-wide: whoever can edit a site's workflow can read its deploy secret, so the account is what keeps one
customer off another's sites. Nobody at the customer gets a Cloudflare login. Repos live in the customer's own
GitHub org.

**Who can run it:** a member of the GitHub org (the creator is repo admin), read on `replypen/site-template`,
project admin in ReplyPen (`rp --project <p> project member ls` → `admin: true`), and the customer's deploy
token: in the env var the fleet file's `hosting` entry names, or saved as `<ENV>=…` in its `deploy_token_file`
(chmod 600; ReplyPen sends it). A teammate continuing an existing site needs no token (the repo secret stays).
Which project's tenants the sites attach to: `replypen_project` in the entry and the company wrapper.
`--project-scope` = a site of the project itself (someone building their own site in their own org, project and
account, no tenants). Why one hosting account per group of repo writers: ReplyPen's internal tenant-sites playbook § Which hosting?

```bash
git -C ~/code/replypen/replypen-brain-skills pull --no-rebase -q || gh repo clone replypen/replypen-brain-skills ~/code/replypen/replypen-brain-skills
KS=~/code/replypen/replypen-brain-skills/skills/website-kickstart/scripts/kickstart_site.py   # adds ReplyPen's --fleet
uv run -q $KS <org> <slug> --self-service --project <rp project> (--tenant <rp tenant> | --project-scope) --name "<name on the site>"
```

That wrapper updates (or clones) `~/code/replypen/replypen-skills` and runs this skill's script. It creates
`<org>/site-<slug>`, sets the repo's deploy secret from your token (GitHub Free cannot share org secrets with
private repos), deploys main to `https://site-<slug>.<subdomain>.workers.dev`, registers and refreshes the
tenant's `role=website` mirror and clones to `~/code/<org>/site-<slug>`. Rerunnable. Then the repo's `AGENTS.md`
+ the global `website-dev` skill drive build, look, preview, publish. `rp` runs on your default login: when
that one is for another project, log in once on a profile of its own (`rp --profile <p> auth login`, pick the
project) and run with `RC_PROFILE=<p>`. A site behind its password gate passes the deploy check on its open
revision marker. Stops with the fix when:

| Message | Fix |
|---|---|
| `<ENV> is not set on this machine` | get the customer's deploy token from ReplyPen into your env |
| `no ReplyPen hosting account for GitHub org …` | run through the fleet wrapper; else ReplyPen adds the org ([one-time setup](#one-time-setup-replypen-once-per-customer)) |
| mirror refresh `ReplyPen's GitHub App cannot read <org>/site-…` | org owner: App `replypen` → All repositories, rerun |
| `UNKNOWN_PROJECT` on `rp project repo ls` | your `rp` login is for another project: `RC_PROFILE` (above), rerun |
| mirror refresh `the project has no GitHub App installation bound` | the App sits on the org but was installed outside this project's flow, and saving it again sends no callback: org owner uninstalls App `replypen` on the org, reinstalls via the `install_url` of `rp --project <p> project github status` (All repositories), rerun |
| `already serves a site, so Worker … is taken` | pick another slug |
| `Not Found` on `site-template/generate` | ask ReplyPen for read on `replypen/site-template` |

### One-time setup (ReplyPen, once per customer)

A ReplyPen operator does this (customers ask ReplyPen; steps in ReplyPen's internal tenant-sites playbook):
1. A Cloudflare account per customer, its workers.dev subdomain, optionally a Cloudflare for SaaS zone (custom
   domains) and a Turnstile widget of its own.
2. Scoped tokens: deploy (Workers Scripts Edit + Account Settings Read, this account only) for the members; host
   (SSL/Certificates + Workers Routes + DNS, the SaaS zone only) for the box.
3. A fleet-file `hosting` entry for the GitHub org; App `replypen` on All repositories; site creators are org members.

Moving a site to the tenant's own domain: [playbook.md § 4](playbook.md#4-go-live-on-the-tenants-domain).

## Deploy pipeline

Every site deploys with the template's `.github/workflows/deploy.yml`, on every push:

```mermaid
flowchart LR
  push[push any branch] --> build["Website build<br/>runs repo code, NO secret, contents:read<br/>uploads output dir"]
  push --> deploy["Website deploy (starts at once)<br/>CLOUDFLARE_API_TOKEN secret<br/>checks out only wrangler.jsonc, fetches wrangler"]
  build -.->|artifact| deploy
  deploy -->|main| live[wrangler deploy → live]
  deploy -->|other branch| prev[wrangler preview --name branch-slug]
```

Both jobs start together: the deploy job fetches wrangler while the build runs, then waits for the `site`
artifact. On `main` it first reuses the merged PR's preview artifact when the trees match, so Publish does
not wait for a rebuild. Push → done: preview ~21 s, Publish ~22 s.

> [!IMPORTANT]
> Chat- and agent-made branches change repo code, so the job that runs that code holds no credential:
> a branch can only shape its own preview. The deploy job runs no repo file, writes
> `/replypen-revision.json` = `{"revision": "<sha>"}`, and is the check-run ReplyPen waits for.

`CLOUDFLARE_API_TOKEN` (repo secret) = `CF_SITES_DEPLOY_TOKEN` (Workers Scripts Write + Account Settings Read
only); `CLOUDFLARE_ACCOUNT_ID` is a repo variable. Any framework works: the build job runs `build.sh`, the deploy
reads `assets.directory`.

Steps (`kickstart_site.py` `STEPS`, one `step_*` method each; `--dry-run` prints the writes): preflight → repo (generate from
`replypen/site-template` and fill the `__…__` placeholders, or `--adopt`) → GitHub App access → deploy → ReplyPen
mirror (`rp project repo add … role=website`, then `rp dev mirror refresh --expect-sha`) → screenshots (+ local clone with `--self-service`/`--clone-to`). Gotchas
the code handles but you may meet:

- **App access needs Checks/Statuses read** on the `replypen` App, else chat edits fail "could not authenticate
  with GitHub"; the step prints the accept URL. An org that forbids classic PATs gets "unverifiable, add by
  hand" + the settings URL; the mirror refresh proves it.
- **Deploy waits on its own `workflow_dispatch` run**, never "any newer check": an older push run can still land a
  failure. The secret is re-set every run, so a rotated token converges on rerun.
- **`form_challenge=turnstile`** is set on the mirror only when `_data/site.yml` has a `turnstile_sitekey`, so the
  server never demands a token the page can't produce. `--mirror-name` when the tenant already has a `site`.
- **Screenshots** (Browser Rendering, 390 + 1280 px): a 429 is the free-tier rate limit, retried.

**Ownership (never touch someone else's site).** Only this machine's record
(`~/.local/state/website-kickstart/<account>-<worker>.json`, written by the run that found the Worker free and
created it) proves a Worker is `<org>/site-<slug>`'s. Nothing the Worker serves counts (a fork keeps the history;
the revision marker is spoofable content). No record ⇒ `--adopt` (provision) or `--force-orphan` (teardown); a
record naming another repo is refused even with those (pick another slug, or delete the record if it is wrong).

**Operator env** (ReplyPen: `~/.config/mise-env/replypen/replypen.env`, hence `mise -C …/replypen exec`):
`CF_SITES_USER_TOKEN` (operator reads + teardown), `CF_SITES_DEPLOY_TOKEN` (goes only into the repo secret),
`GH_SITE_PROVISIONING_PAT` (classic, `repo` + `read:org`; an org that forbids classic PATs gets the `gh` login
token instead), `CF_BROWSER_RENDERING_TOKEN`; plus a `gh` login that owns the org and an `rp` login.

**Verify:** the summary's `deploy run` link is green; `curl https://<live>/replypen-revision.json` names
the head sha of main; a chat edit opens a branch whose `Website deploy` check posts a preview URL. Rerunning
the same command must report every step as already done. Tests (fake GitHub/Actions/Cloudflare/rp world):
`uv run --no-project --with pyyaml --with pillow --with pytest pytest skills/website-kickstart/tests -q`.

**After:** the rest of the path is [playbook.md](playbook.md); keep the site's `AGENTS.md` current (the chat agent
gets it pasted; what belongs there: [website-context](https://github.com/replypen/replypen-brain-skills/blob/main/docs/website-context.md)).
Once a site lives on its own domain, reruns need `--live-url https://www.<domain>`, else they reset the mirror to
workers.dev. Operator-only extras (zone in another Cloudflare account, apex + `www` redirect): ReplyPen's internal
tenant-sites playbook.

**Throwaway:** `--teardown site-<slug>` (add `--self-service` for a customer account) proves ownership first, then
disables `deploy.yml` and waits (≤2 min) until no run is active, since a queued run still holds the secret and
would recreate the Worker; still active ⇒ it stops with nothing deleted. Then it removes the mirror, Worker, App
access (not in self-service: the App is on All repositories) and deploy secret, and renames + archives the repo
(our tokens lack `delete_repo`; it prints the delete command). A rerun resumes a partial teardown.
