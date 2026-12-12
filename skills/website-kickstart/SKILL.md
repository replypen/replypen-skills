---
name: website-kickstart
description: Start and operate a tenant's chat-editable public website, the shared core under each SaaS's company wrapper. playbook.md is the whole path (zoom in, captured + refreshed teaser preview, embeds, screenshot checks, chat edit loop, go-live on the tenant's domain, findability, teardown); kickstart_site.py provisions a site in one command, adopts an existing repo (--adopt) or tears down a throwaway (--teardown); customer team members run it with --self-service on their own gh + rp logins. Use for "maak een website voor deze praktijk/dit kamp", "new tenant site", "teaser/demo site", "zet de website op het eigen domein", moving a site repo onto the standard deploy, or an anonymous FAQ chat on such a site that answers from its own pages (chat.md).
---

# website-kickstart — zero-click site provisioning

Edit in [replypen/replypen-skills](https://github.com/replypen/replypen-skills) only: installed copies are overwritten on update.

> [!IMPORTANT]
> **Start at [playbook.md](playbook.md)**: the whole tenant-site path with its CLI calls; your company wrapper skill
> adds only its own facts. This file is the provisioning command. **Not the operator?** You are a customer team
> member with your own `gh` and `rp` logins: use [provisioning § Self-service](provisioning.md#self-service-customer-team-members-own-logins).

**Intent:** a new tenant website costs one command and no dashboard clicks; the tenant then edits it through
ReplyPen chat. Every step reads live state first, so a rerun after a failure continues where it stopped.

**North star: no site goes live with an unguarded contact form.** Every form is bot-checked by default
(Cloudflare Turnstile, one fleet widget, verified by ReplyPen before any mail goes out); the only human step
is adding a custom domain to the widget.

**North star: a repo writer reaches only their own sites.** Anyone who can push to a site repo (their own Claude
Code / T3, not ReplyPen chat, which pushes without a token) can read its deploy token, and that token reaches every
Worker in its Cloudflare account. So pick hosting by who writes the repo, never by size or convenience:

| Who writes the repo | Hosting | Kickstart |
|---|---|---|
| Only ReplyPen chat and operators | the owner's existing account | operator path |
| A customer's staff, for its tenants | one account + GitHub org + project per customer | `--self-service --tenant <t>` |
| Someone for their **own** site (own company) | own account + own GitHub org + own project | `--self-service --project-scope` |

A new account is a ReplyPen operator's one-time setup ([provisioning § One-time setup](provisioning.md#one-time-setup-replypen-once-per-customer));
never put an outsider's repo on a customer's account or hand them that customer's token.

**Company data stays out of this skill.** Hosting accounts per customer GitHub org and each company's credit
line live in the hosting operator's fleet file, passed as `--fleet` ([provisioning § The fleet file](provisioning.md#the-fleet-file)).
ReplyPen's fleet wrapper (`replypen-brain-skills` `skills/website-kickstart/scripts/`) adds it and runs these
scripts with the same arguments.

```bash
KIT=~/code/replypen/replypen-skills/skills/website-kickstart
FLEET=~/code/replypen/replypen-brain-skills/skills/website-kickstart/fleet.json   # ReplyPen's
mise -C ~/code/replypen/replypen exec -- uv run -q $KIT/scripts/kickstart_site.py <github-org> <slug> --fleet $FLEET \
  --project <rp project> (--tenant <rp tenant> | --project-scope) --name "<name as on the site>" [--dry-run]
```

That is the operator path (Cloudflare + GitHub admin creds, shared "Rootcause Sites" account). Flags: `--help`.
Scope is explicit: `--tenant` = a tenant's site (tenant mirror, form → `/forms/<project>/<tenant>`);
`--project-scope` = the **project's own site** (no tenants): project mirror, so an inherited tenant can't capture
it, form → `/forms/<project>`, landing in the project's tenant-less mailbox. Never invent a tenant just to host a site.

> [!IMPORTANT]
> **One site per tenant, also for design proposals.** Several looks for a customer to choose from live in that
> tenant's `site-<slug>`, never extra Workers or repos: `main` = direction A, branches `variant-b`/`variant-c` =
> the others (branch previews), and `/voorstellen` = the tenant's private proposal page linking them
> ([playbook § 2b](playbook.md#2b-design-proposals-several-directions)). The chosen style becomes `main`, the
> rest is deleted.

A refresh of an existing site starts from that site's own look, never from the template's
([playbook § 2](playbook.md#2-teaser-preview-their-own-site-refreshed)), and every such proposal ships an old-vs-new
report ([before-after.md](before-after.md)); for a site with no old version, see `website-dev`'s
[design references](../website-dev/references/design.md).

**Company sites carry a fixed credit line** (fleet `credit_lines`, by ReplyPen project prefix; [`made_by.py`](scripts/made_by.py)):
the fill step adds it under every page, and a `build.sh` check fails the deploy when it is missing, reworded or
restyled; a proposal page (`proposal_page.py` `credit`) carries it too. Other projects' sites get nothing.
Existing site: `python3 $KIT/scripts/made_by.py <repo> --company <prefix> --fleet $FLEET` on a branch → preview →
owner's OK. Only the company lifts it for one site, with a `.made-by-exempt` file (reason inside; the chat agent
cannot write dotfiles).

Repo + Worker = `site-<slug>`; live `https://site-<slug>.rootcause-sites.workers.dev` (self-service: the
customer's own subdomain), previews `https://<branch>-site-<slug>.…workers.dev`. Output: `✓/✗ step — detail` per
step, then a summary (repo, URLs, deploy run, screenshots in `--out`, default `~/Downloads`) and a chat sentence
to try. ~3 min.

| Need | Read |
|---|---|
| Self-service, error table, one-time customer setup | [provisioning.md § Self-service](provisioning.md#self-service-customer-team-members-own-logins) |
| Deploy pipeline, steps, gotchas, ownership records, env, verify | [provisioning.md § Deploy pipeline](provisioning.md#deploy-pipeline) |
| Teardown of a throwaway (`--teardown site-<slug>`) | [provisioning.md](provisioning.md) **Throwaway** |
| Tenant's own domain | [playbook.md § 4](playbook.md#4-go-live-on-the-tenants-domain), [tenant-domain-guide.md](tenant-domain-guide.md) |
| FAQ chat on the site, its knowledge for the mail agent | [chat.md](chat.md), [public-knowledge.md](public-knowledge.md) |

Tests: `uv run --no-project --with pyyaml --with pillow --with pytest pytest skills/website-kickstart/tests -q`.
